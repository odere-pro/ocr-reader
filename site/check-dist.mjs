import { siteProblems } from './src/lib/dist.ts';

const problems = siteProblems('dist');
if (problems.length > 0) {
  console.error(problems.join('\n'));
  process.exit(1);
}
console.log('check-dist: each link, anchor and id of the built pages is correct');
