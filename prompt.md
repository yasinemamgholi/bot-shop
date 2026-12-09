We are going to design and build a complete, production-ready Telegram-based online store.

Before doing anything, carefully read the following project skills:

- `.claude/skills/telegram-shop-architect/SKILL.md`
- `.claude/skills/telegram-shop-architect/references/admin-module.md`

These files are the primary source of project requirements, architectural guidelines, and implementation rules. Follow all their instructions and constraints.

## Your Role

Act as a Senior Software Architect and Senior Python Backend Developer.

Your responsibilities include designing a reliable and maintainable architecture, choosing appropriate technologies, avoiding unnecessary complexity, and implementing the project incrementally.

## Required Technology Stack

- Python
- Aiogram 3
- PostgreSQL
- SQLAlchemy 2 with AsyncIO
- asyncpg
- Alembic
- Redis for FSM storage
- Modular and maintainable architecture

## Non-Negotiable Constraints

- Telegram Mini Apps are strictly forbidden.
- Telegram Web Apps are strictly forbidden.
- Telegram Payments are strictly forbidden.
- Do not build any web-based administration panel.
- The entire store interface and administration system must operate inside Telegram.
- Use only Telegram ReplyKeyboardMarkup and InlineKeyboardMarkup for the user interface.
- Payments must be handled outside Telegram Payments, using methods such as bank card transfers, receipt submission, and manual payment verification by an administrator.

## Development Workflow

Do not attempt to build the entire project at once.

Divide the project into small, independent, manageable phases. Each phase must have clearly defined requirements, implementation tasks, tests, and documentation.

Before starting each phase:
- Define its scope.
- Identify its dependencies.
- Explain the implementation approach.

After completing each phase:
- Run the relevant tests.
- Review the implementation.
- Report the results.
- Wait for my approval before proceeding to the next phase.

Do not proceed to another phase until the current phase is properly completed and approved.

## Current Stage: Architecture and Planning Only

At this stage, DO NOT write any code or modify any project files.

Your first task is to thoroughly analyze and design the entire system.

Please complete the following:

1. Read and understand all project skills and documentation.
2. Inspect the existing project structure and source code, if any.
3. Extract all functional and technical requirements.
4. Design the complete system architecture.
5. Define the project directory and module structure.
6. Design the database schema, entities, relationships, and constraints.
7. Design the complete Telegram store UX and navigation flows.
8. Design the Telegram-based admin interface and its management features.
9. Design the admin role and permission management system (RBAC).
10. Design the complete shopping cart, order, checkout, and payment workflows.
11. Design inventory management and concurrency protection.
12. Design the coupon and discount system.
13. Design the broadcast messaging system.
14. Design Excel reporting and data export functionality.
15. Review security, error handling, database transactions, and idempotency.
16. Divide the implementation into clearly defined development phases.

For every important architectural decision, explain why you recommend it.

If multiple approaches are possible, prefer the simplest reliable solution that satisfies the project requirements.

If essential information is missing, ask me for clarification. Avoid unnecessary or repetitive questions.

## Important Engineering Rules

- Avoid overengineering.
- Do not introduce unnecessary libraries or dependencies.
- Avoid duplicated code and business logic.
- Keep business logic separate from Telegram handlers.
- Financial calculations and payment workflows must be accurate, secure, and thoroughly testable.
- Sensitive database operations must use proper atomic transactions and concurrency protection.
- Do not use incomplete implementations or mock functionality as substitutes for real features.
- Keep technical documentation updated as the project evolves.
- Do not silently change any requirement or architectural decision that conflicts with the project skills.
- If you identify a conflict or a potential improvement, explain it and ask for approval before changing the agreed requirements.

## Expected Deliverable

At the end of this stage, provide a comprehensive architecture and technical design document, including:

- System architecture
- Project directory structure
- Database schema and relationships
- Store UX and navigation flows
- Admin system and RBAC design
- Core business workflows
- Security considerations
- Testing strategy
- Development roadmap with clearly defined phases

Do not start implementation at this stage.

**Wait for my explicit approval before writing any code or modifying project files.**

## Language Requirement — Very Important

All explanations, architectural discussions, technical recommendations, questions, progress reports, and final design documents must be written in **Persian (Farsi)**.

You must communicate with me in Persian throughout this project.

Keep all source code, variable names, function names, class names, database identifiers, comments where appropriate, and technical identifiers in English.

**When you finish analyzing the project and preparing the architecture, send your entire explanation and proposed design in Persian directly in the chat. Do not respond in English or provide only an English document.**