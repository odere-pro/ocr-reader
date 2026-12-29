---
description: "System limits and access rules, each row held by a test."
tags: [spec, docs]
timestamp: 2026-12-06T22:22:04Z
---

# System limits and access rules

This file lists what `ocr-reader` allows and how far it goes. A test holds each row. Write no history notes: a new measurement becomes a row here and a test.

## Quickstart
```bash
uv run pytest -q tests/test_limits.py tests/test_limits_doc.py tests/test_servers.py
uv run pytest -q -m model -o addopts="" tests/e2e/test_model_e2e.py   # model limits, real Ollama, slow
```

- **Contract:** `tests/test_limits_doc.py` checks that every test named below exists and that each value matches the code. To change a rule, change the code, the test and its row in one commit. Time budgets are for a MacBook Pro M1 with 32 GB.

## Limits
| Limit | Value | Test |
|---|---|---|
| Module lines | 350 | `tests/test_size_limits.py::test_every_module_is_within_the_size_limits` |
| Function complexity | 10 | `tests/test_limits.py::test_complexity_limit_is_enforced_by_ruff` |
| Docstrings, comments and lint directive reasons in code, config, script and build files | 0 | `tests/test_no_free_text.py::test_code_and_config_have_no_free_text` |
| Feature folders without AGENTS.md, TODO.md or tests | 0 | `tests/test_feature_folders.py::test_each_feature_folder_has_docs_and_tests` |
| STE findings in Markdown files, at `ste_level` 1 or more | 0 | `tests/test_docs_style.py::test_every_markdown_file_passes_ste` |
| Core coverage (domain, application) | 90 % | `tests/test_make_targets.py::test_coverage_gates_are_two_separate_thresholds` |
| Adapter coverage (adapters, security, wiring) | 92 % | `tests/test_make_targets.py::test_coverage_gates_are_two_separate_thresholds` |
| `make test all` CPU time | 360 s | `tests/test_suite_budget.py::test_make_test_enforces_a_cpu_budget_and_a_wall_ceiling` |
| `make test all` wall ceiling | 300 s | `tests/test_suite_budget.py::test_make_test_enforces_a_cpu_budget_and_a_wall_ceiling` |
| `ocr-reader --help` wall time | 3.0 s | `tests/test_limits.py::test_cli_help_starts_within_budget` |
| Help loads no heavy reader | none | `tests/test_reader_imports.py::test_cli_help_loads_no_heavy_reader_library` |
| Model-free parse, one file | 1.0 s | `tests/test_limits.py::test_structured_file_parses_with_no_model_within_budget` |
| Model-free parse median, each corpus file | 50 ms | `.claude/skills/ocr-health/scripts/bench_test.py::test_corpus_parses_within_budget` |
| Peak memory, repeated parses | 300 MB | `tests/test_limits.py::test_peak_memory_stays_under_budget` |
| Model calls for CAMT.053, OFX, MT940 | 0 | `tests/test_bank_file_report.py::test_bank_file_reaches_report` |
| Default model | `qwen3.5:latest` | `tests/test_limits.py::test_m1_budget_defaults` |
| Model context | 8192 | `tests/test_limits.py::test_m1_budget_defaults` |
| Image call read timeout | 600.0 s | `tests/test_limits.py::test_m1_budget_defaults` |
| Parallel model calls | 1 | `tests/test_limits.py::test_m1_budget_defaults` |
| Amount digits | 24 | `src/domain/kernel/values/tests/test_money_precision.py::test_an_amount_longer_than_the_digit_limit_is_unreadable` |
| OFX entries per file | 100000 | `src/adapters/readers/tests/test_bank_file_integrity.py::test_ofx_more_entries_than_the_limit_is_an_error` |
| Max file bytes | 52428800 | `tests/test_limits.py::test_m1_budget_defaults` |
| Low-dpi floor | 120 | `tests/test_limits.py::test_input_quality_floors` |
| Sharpness floor | 0.3 | `tests/test_limits.py::test_input_quality_floors` |
| Contrast floor | 140 | `tests/test_limits.py::test_input_quality_floors` |
| Clean-file row accuracy, real model | 0.985 | `tests/e2e/test_model_e2e.py::test_clean_file_reaches_row_accuracy_gate` |
| Silent errors, real model | 0 | `tests/e2e/test_model_e2e.py::test_no_silent_errors` |
| Pattern skip: text cut to | 200 chars | `src/domain/statement/recipe/tests/test_safe_pattern.py::test_matching_reads_only_the_capped_text` |
| Pattern skip: match step budget | 500000 | `src/domain/statement/recipe/tests/test_safe_pattern.py::test_slowest_accepted_patterns_run_fast` |
| Pattern skip: steps above the bound | none | `src/domain/statement/recipe/tests/test_safe_pattern_bound.py::test_no_search_takes_more_steps_than_its_bound` |
| MCP parse without `timeout_s` | 3600 s | `src/adapters/mcp/tests/test_mcp_deadline.py::test_the_default_limit_applies_without_a_timeout` |
| OFX markup that may hide entries | needs review | `src/adapters/readers/tests/test_bank_file_free_text.py::test_ofx_markup_that_may_hide_entries_needs_review` |
| Accounts split out of one bank file | 50 | `src/domain/statement/banks/tests/test_account_split.py::test_a_file_with_more_accounts_than_the_limit_is_not_split` |
| Bank file pages of a doubtful account | needs review | `src/domain/statement/banks/tests/test_account_split.py::test_a_doubtful_file_stays_one_report_that_needs_review` |
| Bank files whose statements point at two banks | no bank | `src/domain/statement/banks/tests/test_bank_file_bank.py::test_statements_that_do_not_all_point_at_one_bank_name_none` |
| Pending rows with balances off the booked chain | needs review | `tests/test_pending_rows.py::test_pending_rows_that_prove_nothing_need_review` |
| Printed balances that match no row | needs review | `src/domain/checks/gates/tests/test_printed_balances.py::test_a_stray_closing_line_that_no_row_reaches_fails` |
| MCP recipes resource: recipes listed | 200 | `src/adapters/mcp/tests/test_mcp_recipes.py::test_listing_is_capped` |
| MCP recipes resource: columns per recipe | 40 | `src/adapters/mcp/tests/test_mcp_recipes.py::test_labels_from_a_document_are_cleaned_and_capped` |
| MCP recipes resource: label length | 48 chars | `src/adapters/mcp/tests/test_mcp_recipes.py::test_labels_from_a_document_are_cleaned_and_capped` |
| Worker job limit, default | 60.0 s | `src/adapters/worker/tests/test_worker.py::test_a_job_limit_is_capped` |
| Worker job limit, most | 300.0 s | `src/adapters/worker/tests/test_worker.py::test_a_job_limit_is_capped` |
| Worker frame header | 65536 | `src/adapters/worker/tests/test_worker.py::test_a_bad_frame_is_refused_without_quoting_it` |
| Sidecar frame header | 65536 | `src/ops/frames/tests/test_frames.py::test_a_header_over_the_limit_is_refused` |
| Sidecar frame payload | 268435456 | `src/ops/frames/tests/test_frames.py::test_a_payload_over_the_limit_is_refused_on_both_sides` |
| Sidecar socket mode | `0660` | `src/adapters/sidecar/tests/test_sidecar.py::test_the_socket_is_a_socket_with_mode_0660` |
| Sidecar model calls at once | 1 | `src/ops/gateway/tests/test_door.py::test_with_limit_one_a_second_call_waits_for_the_held_slot` |
| Sidecar call wait past the job time left | 1.0 s | `src/adapters/sidecar_client/tests/test_link.py::test_a_job_with_little_time_left_gives_timeout_inside_that_time` |
| Worker files per process | 50 | `src/adapters/worker/tests/test_worker.py::test_the_worker_ends_after_its_job_limit` |
| Worker run record size | 1048576 | `src/adapters/container/tests/test_container.py::test_an_oversized_run_record_is_refused` |
| Runs other processes may add | 10000 | `src/adapters/container/tests/test_container.py::test_a_full_run_database_takes_no_more_run_records` |
| Container jobs kept | 20 | `src/adapters/container/tests/test_container.py::test_only_the_newest_jobs_stay` |
| Container log retention | 30 days | `src/adapters/container/tests/test_container.py::test_old_runs_and_events_are_pruned` |
| Log and run page sizes | 25, 50, 100, 200 | `src/adapters/telemetry/tests/test_event_log.py::test_small_helpers` |
| Dashboard query time | 3.0 s | `src/adapters/telemetry/tests/test_event_log.py::test_a_query_past_its_time_is_stopped` |
| Sidecar query rows | 20000 | `src/adapters/sidecar_client/tests/test_query.py::test_a_query_gives_at_most_the_row_limit` |
| Sidecar close waits for open calls | the sidecar time limit | `src/adapters/sidecar/tests/test_sidecar.py::test_close_stops_waiting_for_a_stuck_call_at_the_time_limit` |
| Job counts as stalled after | 660.0 s | `src/adapters/telemetry/tests/test_active_jobs.py::test_a_quiet_job_is_stalled_after_the_model_timeout` |
| Cancel request is looked at every | 0.5 s | `src/application/runs/tests/test_cancel_runs.py::test_the_table_is_not_read_at_every_check` |
| Dashboard action body | 4096 | `src/adapters/dashboard/tests/test_dashboard_actions.py::test_a_post_that_is_too_large_or_odd_is_refused` |
| Inspector status age | 10.0 s | `src/adapters/dashboard/tests/test_dashboard_actions.py::test_a_silent_service_is_unavailable` |
| Progress page refresh | 2 s | `tests/test_limits_doc.py::test_row_value_matches_the_code` |
| Site script of one page, compressed | 30000 bytes | `site/src/lib/dist.test.ts` |
| Site prose of one part | 450 words | `site/src/lib/parts.test.ts` |
| Site top bar on a phone | 120 px | `site/e2e/pages.spec.ts` |
| Site facts older than the code | 0 | `tests/test_site_data.py::test_each_site_fact_file_is_what_the_code_gives` |
| Dashboard build older than its source | 0 | `src/adapters/dashboard/tests/test_dashboard_static.py::test_the_committed_dashboard_build_is_fresh` |
| Server stop grace | 10.0 s | `tests/test_servers.py::test_stop_kills_a_server_that_ignores_sigterm` |

- **Low input quality:** a page below a floor ends `needs_review`, never `ok`. The app skips the zoomed second reading for it.
- **Below the gate:** `XFAIL_CLEAN` in `tests/e2e/test_model_e2e.py` lists the files below 0.985, with the reason.
- **Model latency:** a photo or scan page takes about 50 to 300 s on the M1. The first run after a model load is the slowest.

## Access rules
| Rule | Allowed | Test |
|---|---|---|
| Model endpoint host | `127.0.0.1`, `::1`, `localhost` | `tests/test_limits.py::test_default_model_hosts_are_loopback_only` |
| Remote host in `allowed_model_hosts` | refused | `src/adapters/models/tests/test_models.py::test_a_listed_host_that_is_not_loopback_is_refused` |
| Remote model URL | refused | `tests/test_security.py::test_provider_refuses_remote_url` |
| Model name with a cloud tag | refused | `src/domain/kernel/errors/tests/test_local_model.py::test_a_cloud_tag_is_refused_everywhere_a_name_enters` |
| Model that the server runs elsewhere | refused | `src/domain/kernel/errors/tests/test_local_model.py::test_a_model_the_server_runs_elsewhere_gets_no_document` |
| Ollama model build without an eval record of its digest | refused with `model_not_evaluated`, 0 model calls | `src/adapters/models/tests/test_digest.py::test_a_model_without_an_eval_record_for_its_build_is_not_called` |
| Process on the model port | `allowed_model_servers` only | `tests/test_security.py::test_allowed_model_servers` |
| SSH tunnel on the model port | refused | `tests/test_security.py::test_ssh_tunnel_on_model_port_is_refused` |
| Outbound network in the CLI | loopback only | `tests/test_security.py::test_guard_blocks_dns_and_connect` |
| Offline guard in API and MCP servers | on unless the config sets it | `tests/test_offline_guard_default.py::test_guard_is_on_by_default` |
| API `Host` header | loopback only | `tests/test_host_header.py::test_api_rejects_other_host` |
| Dashboard `Host` header | loopback only | `tests/test_host_header.py::test_dashboard_rejects_bad_host_and_accepts_localhost` |
| Dashboard action `Host` | loopback only | `src/adapters/dashboard/tests/test_dashboard_actions.py::test_a_post_to_another_host_name_is_refused` |
| Dashboard action `Origin` | the dashboard itself | `src/adapters/dashboard/tests/test_dashboard_actions.py::test_a_post_of_another_page_is_refused` |
| Write query through the sidecar | refused | `src/adapters/sidecar_client/tests/test_query.py::test_a_write_query_through_the_sidecar_is_refused` |
| Sidecar socket client outside the socket mode | refused with `PermissionError` | `src/adapters/sidecar/tests/test_sidecar.py::test_a_client_with_the_other_bits_of_the_socket_mode_cannot_connect` |
| Sidecar socket client outside group 10001, in Docker | refused with `PermissionError`; the core service pings | `docker/image_test.py::test_only_a_client_in_the_socket_group_can_ping_the_sidecar` |
| Dashboard action without the page's token | refused | `src/adapters/dashboard/tests/test_dashboard_actions.py::test_a_post_without_the_token_of_the_page_is_refused` |
| Dashboard scripts, CSS, fonts and data | its own server only, nothing inline | `src/adapters/dashboard/tests/test_dashboard_actions.py::test_every_page_has_the_security_headers` |
| Dashboard static files | names in the build list only | `src/adapters/dashboard/tests/test_dashboard_static.py::test_a_name_that_is_not_in_the_build_is_not_found` |
| Config page | no password of an address | `src/adapters/dashboard/tests/test_dashboard_actions.py::test_a_password_in_the_model_address_is_not_shown` |
| Sample data | generated from a fixed seed | `tests/test_samples_synthetic.py::test_no_sample_file_is_outside_the_proof` |
| Synthetic input digest | the SHA-256 of the file bytes | `tests/test_synthetic_digests.py::test_each_listed_digest_matches_the_file_bytes` |
| Model on a `use: app` route | `DEFAULT_MODEL` on a loopback host | `tests/test_model_list.py::test_the_model_list_names_the_one_default_model_on_loopback` |
| Model route `use: eval` | `zdr: true`, `data_collection: deny`, key from `ROUTER_API_KEY` | `tests/test_model_list.py::test_the_eval_route_names_its_key_variable_and_keeps_no_data` |
| Model route `use: eval`, profile `app` | refused with `model_route_refused`, 0 outbound calls | `src/adapters/sidecar/tests/test_eval_route.py::test_the_app_profile_refuses_the_eval_route` |
| Model route `use: eval`, input SHA-256 off the allow-list | refused with `model_route_refused`, 0 outbound calls | `src/adapters/sidecar/tests/test_eval_route.py::test_a_file_off_the_allow_list_is_refused_with_no_outbound_call` |
| Model route `use: eval`, no `ROUTER_API_KEY` | the `eval` profile stops at start with exit 78, 0 outbound calls | `src/adapters/sidecar/tests/test_eval_route.py::test_the_entry_point_exits_78_and_names_the_route_without_its_key` |
| `ROUTER_API_KEY` text | never in a frame, a log, an error or a repr | `src/adapters/sidecar/tests/test_eval_route.py::test_the_key_never_shows_in_a_frame_a_log_an_error_or_a_repr` |
| `ROUTER_BASE_URL` | changes the URL, not the host list | `src/adapters/sidecar/tests/test_eval_route.py::test_a_route_base_url_override_keeps_the_host_list_of_the_models_file` |
| Cancel of a run, API `Origin` | this computer | `src/application/runs/tests/test_cancel_runs.py::test_the_api_refuses_a_cancel_of_another_page` |
| Cancel of a run, dashboard | its own page and token | `src/application/runs/tests/test_cancel_runs.py::test_a_cancel_of_another_page_or_without_the_token_is_refused` |
| Inspector request file | `0600` | `src/adapters/dashboard/tests/test_dashboard_actions.py::test_turning_on_writes_a_private_request` |
| Log reset `Origin` | loopback or none | `src/application/runs/tests/test_log_reset.py::test_a_page_from_elsewhere_is_refused` |
| Log reset without `confirm=reset` | refused | `src/application/runs/tests/test_log_reset.py::test_a_request_that_is_not_clear_deletes_nothing` |
| Server bind address | `127.0.0.1` | `tests/test_servers.py::test_servers_bind_loopback_only` |
| MCP `file_path` input | inside `--root` only | `tests/test_interface_parity.py::test_mcp_refuses_a_path_outside_the_allowed_roots` |
| Wildcard bind | container entry point only | `src/adapters/container/tests/test_container.py::test_the_entry_point_refuses_to_run_outside_a_container` |
| MCP `Host` header | loopback, and one peer name in a container | `src/adapters/container/tests/test_container.py::test_mcp_keeps_its_host_check_on_every_bind` |
| MCP `Host` header, container | one more name, no more origins | `src/adapters/container/tests/test_container.py::test_mcp_takes_one_more_name_and_no_more_origins` |
| Swagger page | no other host | `src/adapters/api/tests/test_swagger.py::test_docs_loads_nothing_from_another_host` |
| `model.call` event | no document text | `src/application/model_calls/tests/test_model_calls.py::test_a_failed_vision_call_is_counted_and_its_text_is_not_logged` |
| Container run database | no document content | `src/adapters/container/tests/test_container.py::test_no_document_content_reaches_the_database` |
| Run shared by the CLI | no document content | `src/adapters/cli/tests/test_share_runs.py::test_parse_shares_its_run_without_content` |
| Worker stdout and stderr | frames, fixed words | `src/adapters/worker/tests/test_worker.py::test_the_process_writes_frames_to_stdout_and_no_document_text_to_stderr` |
| Output files | `0600` | `tests/test_service_lifecycle.py::test_fs_store_writes_via_temp_file_and_replace` |
| Program that holds a server port | never stopped, unless ocr-reader and `--take-over` | `tests/test_servers.py::test_another_holder_is_never_signalled` |
| Server pid and log files | `0600` | `tests/test_servers.py::test_start_writes_private_pid_and_log_and_stop_is_graceful` |
| CSV formula cells | quoted with `'` | `tests/test_security.py::test_csv_formula_injection_neutralised` |
| Domain code | no I/O | `tests/test_architecture.py::test_domain_does_no_io` |
| Core imports | no adapters | `tests/test_architecture.py::test_core_does_not_import_adapters` |

- **No login:** the API, MCP server and dashboard have no authentication. Loopback binding is the only gate.

## See also
- **Guides and decision:** [security.md](security.md) (section Input limits: zip, image, sheet, PDF page and OFX), [servers.md](servers.md), [ADR 0007](adr/0007-quality-limits-as-tests.md).
