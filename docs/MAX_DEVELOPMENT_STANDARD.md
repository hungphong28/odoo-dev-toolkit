# MAX Development Standard

The canonical operational prompt is
prompts/MASTER_PROMPT_VI.txt.

## Entry points

- New VPS: prompts/SETUP_NEW_VPS_VI.txt
- Resume: prompts/RESUME_NEW_CHAT_VI.txt
- Development: prompts/DEVELOPMENT_E2E_VI.txt

## Project context

Use explicit project registration and source groups.
Keep private context outside business repositories.

## Lifecycle

See CONTEXT_LIFECYCLE.md.

## Release control

Project-specific Git workflows and explicit production
approval take precedence over generic automation.

Technical QA does not replace business acceptance.

## Mandatory toolchain / Browser QA

GitHub CLI and Git are required on LOCAL/DEV; use authenticated role-appropriate
access. See BROWSER_QA.md for shared VPS runtime and project isolation.
