## PROMPTS

### Analyze the requirements

```
Read @problem.md  carefully and analyze the requirements::
- Summarize functional and technical requirments
- Identify edge cases and potential performance bottlenecks 
- Suggest suitable algorithms and data structures
- Define acceptance criteria for solution.
DO NOT write any code yet
```

### Technical design

```
Based on the requirements analysis, propose a technical design for this application.

Constraints:
- Use Python.
- Campaigns with zero impressions: leave them out of the CTR ranking
- Ties: break by campaign_id ascending 
- Avoid loading the entire CSV into memory.
- Prefer Python standard libraries where practical.
- Keep the architecture simple and maintainable.
- The application must support CLI execution.

Please provide:
1. Proposed project structure.
2. Responsibilities of each module.
3. Data structures for aggregation.
4. Algorithms for calculating CTR and CPA.
5. An efficient approach for finding Top 10 campaigns.
6. Error handling strategy.
7. Testing strategy.

Do not implement anything yet. Wait for my approval of the design.
```

### Implementation planning and implementation session

```
Based on the approved technical design, create a detailed implementation plan for this project.

Break the implementation into logical and independently executable tasks. Prioritize a simple solution.

For each task, define:
1. Task objective.
2. Detailed implementation scope.
3. Files that need to be created or modified.
4. Acceptance criteria.
5. Required unit or integration tests.
6. Verification commands.

Additional constraints:
- Avoid overengineering or creating too many tasks.
- Avoid implementing multiple unrelated components in one task.
- Prioritize core functionality before optional improvements.
- Identify potential integration risks.
- Do not implement any code yet.

Save the plan as IMPLEMENTATION_PLAN.md.

After creating the plan, present it to me for review and approval.
```

### Implement

```
Implement T1
Implement T2
v.v.
```
