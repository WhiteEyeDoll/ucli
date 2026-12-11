# Coding conventions

[Documentation index](README.md) · [Agent guidance](../AGENTS.md) · [Architecture](design/architecture.md) · [Test suite](testing.md)

Concrete rules for writing ucli code, for people and coding agents alike. [AGENTS.md](../AGENTS.md) sets the boundaries; this document says how code inside them is shaped.

**These rules beat local precedent.** Code that breaks a rule here is refactor debt, not an example to follow. Do not copy a pattern because a neighbouring module uses it. If a rule does not fit a real case, change the rule in this document in the same change and say why.

## Choosing a type

Use exactly one of these kinds for each job:

| What the value is | Kind |
| ----------------- | ---- |
| Any record of fields: API payloads, what a create or update sends, profiles, files on disk, results | pydantic `BaseModel`, subclassing one of the shared bases (below) |
| An object that holds a live resource, such as the transport's HTTP session or a client | an ordinary class |
| A behaviour several classes provide, where a test needs a fake | `typing.Protocol` |
| A closed set of strings, such as a network's management type | `type Name = Literal[...]`, defined once in the module that owns it; there are no enums |
| A primitive with rules, such as a VLAN ID or an API key | an `Annotated[...]` alias, defined once and reused everywhere |

If pydantic can build it without `arbitrary_types_allowed` or `SkipValidation`, it is a `BaseModel`; never use those escape hatches. Do not use dataclasses, pydantic dataclasses, `NamedTuple`, `TypedDict`, ad-hoc tuples as records, or dicts with fixed keys passed between functions.

Parse what comes from outside, a response body, a file, an option, once, at the edge that receives it. Code further in receives typed values, never the raw `dict`.

## Pydantic

- **Config comes from a shared base** in `ucli/models.py`; do not write a `ConfigDict` on an individual model. Every base sets `hide_input_in_errors=True`, so a validation error never echoes what was sent or typed, and `frozen=True`.
  - `Record`: ucli's own records. `extra="forbid"`, `strict=True`.
  - `Payload`: what the API returns. The transport parses a response keeping unknown fields aside at every depth, and `unknown_fields()` reports them, so a newer console can still be read ([why](design/client.md#models)); built in Python, a payload refuses one.
  - `Settings`: what of a resource a user sets, with neither role of its own: the fields a resource's details and its write model share, and a part of a resource both read and written, such as a network's IPv4 configuration. A setting takes any value the console may hold. Optional settings default to absent; nothing defaults to a value the console would otherwise choose.
  - `WriteModel`: what a create or update sends, a kind of `Settings` with `to_wire()`, which leaves absent settings out of the request. It narrows a setting a write cannot send, such as a VLAN ID above 4009. `extra="forbid"`, because the caller wrote every field.
  - `Payload`, `Settings`, and `WriteModel` share one configuration, with `extra="forbid"` and wire names. A resource's details combine its settings with `Payload`, and its write model combines them with `WriteModel`; no model is both a payload and a write model.
- **Wire names are aliases.** Fields are snake_case; the shared bases give them the API's camelCase as aliases, and serialize by alias.
- **Validation lives on types.** Before writing a validator, use `Field` constraints, pydantic types, or an existing alias. A rule for more than one field becomes an `Annotated` alias with an `AfterValidator`. Use `field_validator` only for a rule specific to one field of one model, and `model_validator(mode="after")` only for invariants across fields. Validators never do I/O.
- **A quirk is handled where it is parsed**, with a comment naming its entry in `spec/known-differences.toml`, such as the empty strings in `trustedDhcpServerIpAddresses`.
- **One way in.** Call `model_validate` only on untrusted or unstructured input; trusted code constructs models with keyword arguments. Never build a dict just to validate it, and never `model_dump` a model to rebuild the same model.
- **Discriminated unions** for resources whose shape depends on a field, such as a network's `management`, with one model per variant.
- **Secrets** are `SecretStr`: an API key, a WiFi passphrase.
- **A setting says what it is** in a docstring under it, which is its description and a `create` template's comment on it: from the API reference's description where it has one, corrected where the API behaves otherwise. A field fixed to one value, such as `management`, needs none.

## Collections and primitives

- Immutable data holds `tuple[X, ...]` for ordered values and `frozenset[X]` for sets. Mutable working values use `list`, `set`, and `dict`; a frozen model does not hold a `list` or `dict`.
- Parameters accept the abstract type the function needs (`Sequence`, `Iterable`, `Mapping`); return values are concrete.
- Use the named aliases in signatures too: a network ID parameter is `NetworkId`, not `UUID` or `str`.
- Datetimes are timezone-aware and in UTC.
- `None` means absent or unknown. Do not use `""`, `0`, or `-1` as sentinels.
- Options that exclude each other are one field, not several booleans. Boolean parameters are keyword-only.

## Component responsibilities

Each package does its own job and only that; the [architecture](design/architecture.md#packages) says which owns what, and its "Does not own" column binds as much as "Owns".

- **The transport** owns HTTP: the session, authentication, TLS, timeouts, decoding, error translation, and reading pages. It knows no resource.
- **A resource** owns its paths, its models, and its filterable properties, and is the only code that names them.
- **Filtering** owns the expression syntax: parsing, rendering, quoting, and checking an expression against a resource's declaration.
- **The application layer** owns what every front end does the same: the configuration and credential files, choosing a connection, adding a console, opening one and resolving the site a command works on, the resource file format, and the steps of a create, an edit, and a delete. It prompts and prints nothing: what only a front end can do, asking a person or running their editor, reaches it as a callback.
- **The CLI** owns options, prompts, the editor, the wording of a confirmation, rendering, and exit statuses. It opens consoles and changes resources only through the application layer, and never repeats one of its rules.
- **One rule, one owner.** A rule is implemented and worded in exactly one place; anything else that needs it calls the owner.
- **The test.** Each package's tests show its responsibility without the others' internals: resource tests run against a local fake of the API, and CLI tests against the same fake, through the library, with a scripted terminal. A second fake, of the resources, would repeat the fake API's behaviour and could drift from it. A test that needs another package's internals points to a leak.

## Resources

Every resource has the same parts in the same places: its models, its filter declaration, and its operations, in `resources/<name>.py`, on the shared bases in `resources/listing.py` and `resources/editable.py`; and its commands in `cli/commands/<name>.py`, which says only what is the resource's own and gets the commands every resource has from `cli/resources.py`. A behaviour change in one resource's shared parts, such as how `list` reads pages or how `edit` confirms, is made where every resource gets it, not in one resource.

## Asynchronous code

- The library's operations are coroutines. Nothing in the library blocks the event loop: no blocking I/O, `time.sleep`, or synchronous HTTP; ruff's `ASYNC` rules check what they can.
- What holds a connection is opened and closed with `async with`, and closed on every path, cancellation included.
- The CLI runs one event loop per command, with `asyncio.run`; a prompt or the editor between requests runs in a worker thread (`asyncio.to_thread`).

## Duplication

- Before writing a helper, search for an existing one.
- Do not copy a block of four lines or more, in tests as in the code they test. Near-duplicates with renamed identifiers count as copies too; extract or parameterize.
- Each user-facing message and error code is defined once.

## Functions and modules

- Split a function when it grows past a cyclomatic complexity of 10 or 50 statements, along its responsibilities, before adding to it. Commands follow *parse options → resolve what they refer to → act → render*.
- Functions take at most five parameters, and at most three positionally; the rest are keyword-only. A Typer command declares one parameter per option, so it is exempt from the count (`# noqa: PLR0913` with that reason), but takes every option keyword-only.
- No wrappers that only forward or rename, no re-exports under another name, no unused parameters, and no code kept for later.
- Module-level mutable state is only for process-wide resources, and says why in a comment.

## Errors

- Raise a `UcliError` subclass whose message is safe for users, with a short `snake_case` code.
- Never put an API key, a request body, or any part of a response but the API's own error `code` and `message` into a message. Use `raise ... from None` when the cause may carry private data.
- Catch `Exception` only at a boundary that turns anything into a safe error, with a comment saying so.
- Give an exception class to each way a caller handles errors, and carry the exact variant as a code. Add a class only when a caller catches it specifically.

## Comments, docstrings, and names

- Comments explain intent, constraints, and tradeoffs, never what the next line does. Do not narrate history unless the comment explains code that still handles it.
- A claim about the API's behaviour names its basis: a test against the test server, an entry in `spec/known-differences.toml`, or the API reference.
- Use the [glossary](glossary.md) terms: one concept has one name across code, CLI output, and documents.
- Update the affected documents in the same change.

## Documents

- A shell code block holds one action, such as one command, so a reader who copies the block runs exactly that.
- Prose before each block says what it does. A shell block holds no comments.

## Tests

Follow the [test-suite guide](testing.md). In addition:

- Shared fakes live in `tests/support/` and are typed against what they replace.
- Assert behaviour and contracts, not private attributes or internal call order.
- Parametrize near-identical tests instead of copying them.
- A new test must fail without the change it guards.

## Enforcement

- Ruff bans dataclasses, pydantic dataclasses, `SkipValidation`, `NamedTuple`, `TypedDict`, `namedtuple`, and `enum` (`TID251`), and limits complexity (`C901`), statements (`PLR0915`), arguments (`PLR0913`), and positional arguments (`PLR0917`).
- pylint runs one check, `duplicate-code`, over every Python file.
- The architecture tests (`tests/test_architecture.py`) read every import from the source: no library package imports a front end, Typer, Click, or Rich, and no module imports another by a computed name.
- The conventions tests (`tests/test_conventions.py`) check what ruff cannot: every model subclasses a shared base, nothing outside `ucli/models.py` names `ConfigDict` or `model_config`, nothing names `arbitrary_types_allowed`, no model is both a payload and a write model, and every setting is described.
- Reviewers check the rest by hand.
