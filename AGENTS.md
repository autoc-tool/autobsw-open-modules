# Development rules

## Language policy

- Write errors, exceptions, diagnostics, logs, CLI and TUI messages in English.
- Use English for built-in AI tool names, descriptions, parameter help, examples and tool-generated results.
- Localize desktop prompts, labels and action feedback using the selected UI language. Keep diagnostic details in English and pass structured status codes and values to the UI instead of matching translated text.
- Preserve user input, project data, paths, third-party messages and multilingual input recognition. Keep identifiers and protocol values stable when changing message text.
- Apply the same English wording rules to module validation rules, validator scripts and generated diagnostics. Keep rule IDs and diagnostic locations unchanged.
- Write changelog entries in concise Chinese without implementation details.
