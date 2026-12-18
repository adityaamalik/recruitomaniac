# Working with Aditya on Recruitomaniac

- When Aditya asks for a plan first, wait for his approval before implementing. Once he approves a scope, drive it through implementation, tests, and a draft pull request.
- Use one descriptive feature branch and one draft PR per issue. Continue pushing small, independently reviewable commits with their tests to that branch until the issue is complete. Use plain-language branch names without a tool-name prefix.
- Use Aditya Malik as the sole commit author and the authenticated GitHub account `adityaamalik` for PRs. Aditya reviews and merges each PR himself.
- Comment the code where a decision or constraint needs explanation. In the PR body, track the issue checklist, explain how to review the commits, and identify any deployment steps before merge.
- Keep the issue's local walkthrough updated after each feature increment. Write the Markdown file in `.review-notes/PR-<number>.md`. Include excerpts from the actual diff, explain them in plain English, and teach the AI engineering concept where one applies. For infrastructure work, explain the engineering concept and how the AI workflow will use it. Link the walkthrough in chat. Keep these notes out of commits and PRs.
