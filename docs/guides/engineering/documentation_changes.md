# Change maintained documentation

English | [简体中文](documentation_changes.zh.md)

Start with the [documentation index](../../README.md) to find a document's authority and canonical home. Prefer updating an existing source of truth to starting another page.

1. **Classify before moving.** Choose the document's primary purpose. Split a guide out of a policy only when it helps someone complete a distinct task. Keep maintained language companions together. Check incoming references, machine consumers, and evidence retention before moving or deleting anything.
2. **Follow the link from the reader's entry point.** Update navigation, source references and other affected material in the same change. Search for inbound references to the old path as well as the old filename; check relative links and heading anchors from the new paths; the same relative target can resolve differently after a move.
3. **Record only what you checked.** From the checkout, use `git diff --check` for whitespace in unstaged changes and `git diff --cached --check` for staged changes. Neither validates Markdown links. Check those separately, and report which documented procedures, if any, you ran. If a specification and implementation disagree, record the discrepancy for its owner rather than editing either source to imply agreement.
