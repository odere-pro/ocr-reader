"""Stage 3 of ``ParseStatement``: bank, recipe (stored, alias or model-drafted), gates, break repair, learning.

Mixed into ``ParseStatementService`` by ``pipeline``; what it needs from there is declared in ``stage_host``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from application.account_runs import account_runs
from application.agents import DraftInput, draft_recipe
from application.attempt import Attempt, flag_unclear
from application.bank_id import identify_bank
from application.recipe_guard import guard_recipe
from application.report_build import build_report
from application.reread_record import clear_proven, record_reread
from application.stage_extract import REPAIR_REASON, repair_context, repair_verdict
from application.stage_host import StageHost
from application.zoom_read import note
from domain.account_split import only_account
from domain.banks import ACCEPT, detect_bank, header_text
from domain.date_checks import statement_period
from domain.document import DocPage, SourceTable
from domain.errors import NoTableFound
from domain.gates import MODEL_METHODS, count_transaction_lines, evaluate, input_gates
from domain.layout import looks_like_data
from domain.mapping import alias_mapping, header_signature, retype_currency_dates
from domain.recipe import BANK_FILE_KINDS, ReaderSpec, Recipe, RecipeRun, apply_recipe, make_sample, recipe_from_mapping
from domain.report import AccountInfo, BankInfo, Gate, StatementReport
from domain.skip_patterns import refused_gates
from domain.statement_codes import statement_codes

if TYPE_CHECKING:
    from application.pipeline import _Job
    from domain.recipe import FileKind

# Gates whose failure says "the recipe is wrong" (worth another draft) rather than "the reading is wrong".
MAPPING_GATES = {"rows_found", "no_parse_errors"}


class TransformStage(StageHost):
    # ------------------------------------------------------------------ transform: recipe → gates

    def _transform(self, job: _Job) -> StatementReport:
        head = "\n".join(header_text(p.text) for p in job.pages[:1])  # page 1 only: later pages repeat body text
        if job.read and job.read.images:
            head += "\n" + "\n".join(header_text(img.text_layer) for img in job.read.images[:1])
        tables = [t for p in job.pages for t in p.tables]
        primary = self._primary(job, tables)
        kind = self._kind(job, primary[0])
        stored = self.recipes.find(kind, primary[0].header, head)
        job.period = statement_period(head)
        bank, account, context, early = self._detect_bank(job, head, primary, kind, stored)
        attempt = early or self._resolve(job, tables, primary, kind, stored, bank, head, context)
        attempt = self._reread_failing_pages(job, attempt, bank, head, context)
        self._learn(job, attempt)
        attempt.accounts = account_runs(job.pages, attempt, context, lambda run, pages: self._gate(job, run, pages))

        file_type, layout = job.meta.input.file_type, attempt.recipe.id
        report = build_report(attempt, job.pages, account=account, bank=bank, file_type=file_type, layout_id=layout)
        self._quality(job, report, attempt)
        if any(run.normalised.unverified_signs for run in attempt.runs):
            job.meta.quality.warnings.append("row 1 sign could not be verified without opening balance")
        return report

    def _kind(self, job: _Job, table: SourceTable) -> FileKind:
        page = next((p for p in job.pages if p.number == table.page and table in p.tables), None)
        file_type = job.meta.input.file_type  # set by the reader from its own FileKind
        if file_type in BANK_FILE_KINDS or page is None or page.method == "sheet":  # MT940 pages are method="text"
            return cast("FileKind", file_type)
        return "pdf" if page.method == "text" else "image"

    def _primary(self, job: _Job, tables: list[SourceTable]) -> list[SourceTable]:
        """The transaction table layout: the header shared by the most data rows."""
        groups: dict[str, list[SourceTable]] = {}
        for t in tables:
            if any(looks_like_data(r) for r in t.rows[:10]):
                groups.setdefault(header_signature(t.header), []).append(t)
        if not groups:
            raise NoTableFound("no transaction table found" if tables else "no tables found in the document")
        return max(groups.values(), key=lambda g: sum(len(t.rows) for t in g))

    def _gate(self, job: _Job, run: RecipeRun, pages: list[DocPage] | None = None) -> list[Gate]:
        pages = job.pages if pages is None else pages
        flag_unclear(run)
        page_warnings = [f"page {p.number}: {w}" for p in pages if p.method != "sheet" for w in p.warnings]
        gates = evaluate(
            run.normalised,
            source_lines=self._source_lines(job, run),
            failed_pages=job.meta.quality.failed_pages,
            page_warnings=page_warnings,
            model_pages={p.number for p in pages if p.method in MODEL_METHODS},
        )
        gates += input_gates(run, pages, job.debug, {n: i.quality for n, i in job.images.items()})
        return gates + refused_gates(run.refused_patterns)

    def _source_lines(self, job: _Job, run: RecipeRun) -> int | None:
        """Independent row count: transaction-looking lines in the PDF text layer, when every row came from it."""
        pages = {r.page for r in run.applied.rows}
        text_pages = [p for p in job.pages if p.number in pages and p.method == "text"]
        if not text_pages or len(text_pages) != len(pages) or any(p.number not in job.images for p in text_pages):
            return None  # also None for bank-file pages, which have no image
        return sum(count_transaction_lines(job.images[p.number].text_layer) for p in text_pages)

    def _resolve(
        self,
        job: _Job,
        tables: list[SourceTable],
        primary: list[SourceTable],
        kind: FileKind,
        stored: Recipe | None,
        bank: BankInfo,
        head: str,
        ctx: dict[str, Any],
    ) -> Attempt:
        info = job.meta.recipe
        if stored is not None:
            run = apply_recipe(tables, stored, **ctx)
            if run is not None:
                info.method, info.origin = "recipe", stored.origin
                return Attempt(stored, run, self._gate(job, run))

        attempt = self._alias(job, tables, primary, kind, bank, ctx)
        if attempt is not None:
            failed = {g.name for g in attempt.gates if not g.passed}
            if not (failed & MAPPING_GATES) or not self._may_draft(job):
                return attempt
            drafted = self._draft(job, kind, primary, tables, bank, head, ctx, first_errors=attempt.recipe_failed)
            return drafted if drafted and len(drafted.recipe_failed) < len(attempt.recipe_failed) else attempt

        if not self._may_draft(job):
            raise NoTableFound(f"no recipe for this {kind} layout and its column names are not known")
        drafted = self._draft(job, kind, primary, tables, bank, head, ctx)
        if drafted is None:
            raise NoTableFound("the model could not draft a usable recipe for this layout")
        return drafted

    def _alias(
        self, job: _Job, tables: list[SourceTable], primary: list[SourceTable], kind: FileKind, bank: BankInfo, ctx: Any
    ) -> Attempt | None:
        """The recipe built from known column names, run and gated; None when the header has unknown names."""
        alias = alias_mapping(primary[0].header)
        if alias is None:
            return None
        alias = retype_currency_dates(alias, [r for t in primary for r in t.rows])
        first = apply_recipe(tables, recipe_from_mapping(alias, kind, origin="alias", bank=bank.name), **ctx)
        reader = ReaderSpec(encoding=job.meta.input.encoding, delimiter=job.meta.input.delimiter)
        normalised = first.normalised if first else None
        recipe = recipe_from_mapping(alias, kind, origin="alias", bank=bank.name, normalised=normalised, reader=reader)
        run = apply_recipe(tables, recipe, **ctx)
        if run is None:
            return None
        job.meta.recipe.method, job.meta.recipe.origin = "alias", "alias"
        return Attempt(recipe, run, self._gate(job, run))

    def _may_draft(self, job: _Job) -> bool:
        if job.meta.input.file_type in BANK_FILE_KINDS:
            return False  # CAMT/OFX/MT940 are structured: never a model call
        return bool(job.request.options.use_agents and self.llm is not None and job.model)

    def _draft(
        self,
        job: _Job,
        kind: str,
        primary: list[SourceTable],
        tables: list[SourceTable],
        bank: BankInfo,
        head: str,
        ctx: dict[str, Any],
        first_errors: list[str] | None = None,
    ) -> Attempt | None:
        """The model drafts a recipe; code runs it and the gates judge it; failures go back, ≤ max revisions."""
        assert self.llm is not None  # noqa: S101  # type narrowing; checked by the caller
        rows, info = [r for t in primary for r in t.rows][:12], job.meta.input
        rule, errors, previous, best = self.banks.get(bank.name) if bank.name else None, first_errors, None, None
        draft = DraftInput(
            kind=kind,
            header=primary[0].header,
            rows=rows,
            preamble=head,
            bank=bank.name,
            delimiter=info.delimiter,
            encoding=info.encoding,
            country=bank.country or (rule.country if rule else None),
            sheet=dict(enumerate(info.sheets, start=1)).get(primary[0].page),
        )
        for revision in range(self.settings.max_recipe_revisions + 1):
            self._check(job)
            draft.errors, draft.previous = errors, previous
            recipe, action, previous = draft_recipe(self.llm, job.model, draft, job.agent_calls, self._called(job))
            job.meta.agent_actions.append(action)
            job.meta.recipe.revisions = revision
            recipe, empty = guard_recipe(recipe, primary)
            run = apply_recipe(tables, recipe, **ctx) if recipe else None
            if recipe is None or run is None or empty:
                errors = empty or [action.outcome if recipe is None else "the recipe's columns don't match the header"]
                continue
            attempt = Attempt(recipe, run, self._gate(job, run))
            failed = attempt.recipe_failed
            action.outcome = "passed the recipe gates" if not failed else "failed: " + "; ".join(failed)[:300]
            if best is None or len(failed) < len(best.recipe_failed):
                best = attempt
            if not failed:
                break
            errors = failed
        if best is not None:
            job.meta.recipe.method, job.meta.recipe.origin = "model", "model"
        return best

    def _reread_failing_pages(
        self, job: _Job, attempt: Attempt, bank: BankInfo, head: str, ctx: dict[str, Any]
    ) -> Attempt:
        """Pages whose rows break the balance chain or the date check are read once more by the model, told what
        broke there. A re-read is kept only if that page's problems strictly drop (and nothing gets worse overall)."""
        pages = sorted(p for p in attempt.run.normalised.break_pages if p in job.images and p not in job.retried)
        if not pages or not self.settings.ocr_retries or self.ocr is None:
            return attempt
        repaired: list[int] = []
        for number in pages:
            self._check(job)
            n = attempt.run.normalised
            if number not in n.break_pages:  # fixed by the re-read of a page before it
                continue
            image = job.images[number]
            idx = next(i for i, p in enumerate(job.pages) if p.number == number and p.method != "sheet")
            old = job.pages[idx]
            redo = self._repair_read(job, image, text_page=old.method == "text", repair=repair_context(n, number))
            if redo is None:
                continue
            result, tables, warnings = redo
            job.pages[idx] = DocPage(
                number=number,
                method="ocr+text_layer" if image.text_layer else "ocr",
                text=result.markdown,
                tables=tables,
                model=result.model,
                seconds=old.seconds + result.seconds,
                attempts=old.attempts + 1,
                warnings=warnings,
            )
            run = apply_recipe([t for p in job.pages for t in p.tables], attempt.recipe, **ctx)
            again = Attempt(attempt.recipe, run, self._gate(job, run)) if run is not None else None
            kept, outcome = repair_verdict(n, run.normalised if run else None, number)
            done = f"{outcome}, {len(warnings)} warning(s)"
            note(job, "ocr_retry", f"page {number}: {REPAIR_REASON}", done, result.seconds)
            if not kept or again is None:
                job.pages[idx] = old
                continue
            record_reread(job.meta.extraction, job.debug, job.pages[idx], result.markdown)
            attempt = again
            repaired.append(number)
        texts, meta = {n: i.text_layer for n, i in job.images.items()}, job.meta
        run = attempt.run
        if clear_proven(job.pages, meta.extraction, meta.agent_actions, texts, run, attempt.recipe, repaired):
            attempt = Attempt(attempt.recipe, run, self._gate(job, run))
        return attempt

    def _learn(self, job: _Job, attempt: Attempt) -> None:
        """A recipe that passed every gate (built from aliases or drafted) is saved with a regression sample."""
        info = job.meta.recipe
        info.id = attempt.recipe.id
        mapping = attempt.run.mapping
        info.columns = {h: t for h, t in zip(mapping.header, mapping.targets, strict=True) if h}
        info.extra_columns = [h for h, t in zip(mapping.header, mapping.targets, strict=True) if t == "extra" and h]
        if attempt.failed or info.method not in ("alias", "model"):
            return
        if job.meta.input.file_type in BANK_FILE_KINDS:
            return  # every bank writes these alike: one bank's recipe would name another's layout
        bank, n = job.meta.bank, attempt.run.normalised
        # A poisoned recipe is permanent: known bank, clean non-trivial parse, and a balance chain for a model mapping.
        if bank is None or not bank.name or bank.confidence < ACCEPT or not attempt.recipe.bank:  # never slug "any"
            return
        if len(n.transactions) < 3 or n.parse_errors or (info.method == "model" and n.balance_check.pass_rate is None):
            return
        if not (job.request.options.learn_recipes and self.settings.learn_recipes):
            return
        primary = next(t for p in job.pages for t in p.tables if attempt.run.mapping.header == t.header)
        sample = make_sample(primary, attempt.recipe)
        info.location = self.recipes.save(attempt.recipe, sample)
        info.saved = True
        self._emit(job, "recipe.saved", recipe=attempt.recipe.id, origin=attempt.recipe.origin)

    def _detect_bank(
        self, job: _Job, text: str, primary: list[SourceTable], kind: FileKind, stored: Recipe | None
    ) -> tuple[BankInfo, Any, dict[str, Any], Attempt | None]:
        """Rules, then a known format's recorded bank if printed here. The model only when a new format's alias recipe
        fails a gate: an unknown bank is never saved, so a clean alias parse never asks it (rule 1)."""
        rules, tables = self.banks.rules(), [t for p in job.pages for t in p.tables]
        is_bank_file = job.meta.input.file_type in BANK_FILE_KINDS
        codes = statement_codes(job.pages) if is_bank_file else None
        detection = detect_bank(text, [t.header for t in tables], rules, codes)
        bank, account, early = detection.info, detection.account, None
        if is_bank_file:
            account = own.account if (own := only_account(job.pages)) else AccountInfo()
        elif not detection.accepted and stored is not None:
            if stored.bank and stored.bank.lower() in text.lower():
                evidence = [f"recipe {stored.id}; name printed in the header"]
                bank = BankInfo(name=stored.bank, confidence=0.8, method="recipe", evidence=evidence)
        elif not detection.accepted and self._may_draft(job) and text.strip():
            early = self._alias(job, tables, primary, kind, bank, self._context(job, bank, account))
            if early is None or early.failed:
                early, bank = None, self._ask_bank(job, text, detection, rules, bank)
        rule = self.banks.get(bank.name) if bank.name else None
        job.meta.bank = bank = bank.model_copy(update={"key": rule.key if rule else None})
        self._emit(job, "bank.detected", bank=bank.name, method=bank.method, confidence=bank.confidence)
        return bank, account, self._context(job, bank, account), early

    def _ask_bank(self, job: _Job, text: str, detection: Any, rules: Any, bank: BankInfo) -> BankInfo:
        assert self.llm is not None  # noqa: S101  # type narrowing; _may_draft checked it
        info, action = identify_bank(self.llm, job.model, text, detection, rules, job.agent_calls, self._called(job))
        job.meta.agent_actions.append(action)
        return info if info is not None and info.name and info.confidence >= bank.confidence else bank

    def _context(self, job: _Job, bank: BankInfo, account: Any) -> dict[str, Any]:
        opts, rule = job.request.options, self.banks.get(bank.name) if bank.name else None
        return {
            "account": own.id_keys if (own := only_account(job.pages)) else account.iban or account.number,
            "default_currency": account.currency or (rule.currency if rule else None) or opts.default_currency,
            "period": job.period,
            "day_first": rule.day_first if rule else opts.day_first,
            "check": lambda: self._check(job),
        }
