# Selected Agency member admission evidence

中文：[选定 Agency Member 准入证据](consumer_agency.zh.md).

The SDK declares detached, algorithm-independent selected
[member admission and Policy interface descriptions](consumer_agency.py).
The first concrete [embedded neutral record adapter](../../python/simulation/consumer_agency.py)
reads the actual existing resource-admitted, active
[DecisionRuntimeRoster member](../../python/tasking_contracts/common/decision_runtime.py)
and its existing [Policy admission](../../python/tasking_contracts/policy.py).
It uses the same actual member/resource and record-generation checks as the
[neutral record journal owner](consumer_record_journal.md), not a new
Agency scheduler, registry, binding or admission algorithm.

- Family: `agency_policy_tasking`
- Exact contract: `ef.agency.selected_member_admission`, version `1`
- Deployment: trusted caller-serialized embedded scoped selected read
- Qualified owner: existing admitted resource-backed neutral text-record
  member (no decision execution or arbitrary policy attachment).

## Access and owner boundary

Trusted assembly already holds actual independently selected current
`NeutralRecordEndpoint` values, including the real roster, issued member
reference, exact independently selected checkpoint descriptor/artifact pins
and record expectation. It prebinds those members to explicitly separate
local Host scopes; the Host does not discover roster members, negotiate
new roles, load Policy resources, reset owners or choose a caller-supplied
member name.

```python
from echelon_forge_sdk.contracts.consumer_agency import AGENCY_MEMBER_ADMISSION_SERVICE
from python.simulation.consumer_agency import create_neutral_agency_admission_host

# Trusted assembly supplies these actual, independently selected two members.
host = create_neutral_agency_admission_host(
    (first_endpoint, second_endpoint), max_active_sessions=2,
)
route = AGENCY_MEMBER_ADMISSION_SERVICE
first, second = host.available_scoped_selections()
try:
    first_session = host.attach(first)
    first_reader = first_session.service(
        route.family, contract_ref=route.contract_ref, contract_version=route.contract_version,
    )
    reading = first_reader.read()
    # actual owner selection, not a grant or action endpoint
    print(reading.admission_state, reading.role_id, reading.observation.view_ref)
finally:
    host.close()
```

The assembly selects 1..64 distinct actual owner generations at most and an
explicit 1..1024 live session limit for this Host. Every scoped attachment
uses the existing `EmbeddedReadHost` lifecycle and preflight read; there is
no unscoped fallback or arbitrary dispatch. Independent attachments to the
same member return the same selected source, with separate Host-issued
local access IDs. Closing one releases that reader/capacity only. A refused
attach preflight cannot leak capacity; a held stale session still occupies
its slot until explicitly closed. Host scope revocation closes only affected
local readers. Host closure does not close the actual roster or record owner.
All underlying owner activity remains externally serialized by trusted assembly.

The actual roster validates the original issued member, active scheduler,
owner Policy admission/binding and both resource pins on every read. A
neutral record owner must still be the exact selected owner and generation.
An ordinary record write within that same selected generation does not
rebind the Policy/member. A roster reset, replacement, retirement, direct
neutral model reset/close, changed resource, foreign member or stale
expectation cannot be refreshed by consumer input. Stale owner reads and
assembly preflight refuse explicitly through the existing local
`ConsumerRefusal(OWNER_REFUSED)` boundary. Wrong Host scopes or contracts
refuse; local closure refuses local access. Retained detached readings are
historical observations only.

## What the actual description means

`AgencyMemberAdmissionEvidence` contains:

- Exact prebound local scope, selected actual record owner generation, agent
  label, member reset index and both raw resource pins. Distinct selections
  may have identical member/Policy names, pins and reset index; those
  detached labels do not substitute for the actual owner and lifetime.
- Actual already admitted Policy ID/version, selected agent role/domain,
  validated admission schema, declared checkpoint source/owner references,
  stateful flag, scheduler status and configured scheduler decision period.
  `CURRENT_ADMITTED` / `running` reports the observed current supported
  member, not that its model can execute arbitrary actions, produce a
  decision now, or that an external participant has been authorized.
- The existing declared observation view ID/version, required and optional
  field descriptors (name, schema, shape, unit, source layer and frame),
  declared owner-input requirement and, if present, the actually admitted
  owner view reference/version. These are descriptions, not observation
  values or proof that optional fields exist, are visible, or can be read.
- The existing declared action interface ID/version, dimension, timing and
  authority-scope label. These are descriptions, not grants, an executable
  action endpoint, a validated decision proposal or adjudicated outcome.
  The qualified neutral record owner has no decision output; describing
  its declared interface does not change that fact.

The generic SDK value layer supplies no runtime imports or live admission
marker, roster/member handle, model, grant sets, callback, record text,
current observation values, command, intent, task or message payloads. It
does not reconstruct the admitted Policy/binding/agent from descriptions.
The new neutral route is not a new observation projection or a substitute
for existing selected Information views. It checks owner evidence instead
of trusting caller-supplied status or a detached descriptor.

## Remaining WP4 acceptance gates

This supplies actual scoped *existing member* admission/status and declared
interface inspection only. It does not implement general Agency discovery
or relationships, external Policy or human participation, new role/resource
binding, visibility-limited observation values and decision context,
decision/task/intent/action/message submission, per-decision authorization,
hold/cadence adjudication and effects, generalized participant lifecycle,
complete state closure, asynchronous/remote participation, or cross-release
compatibility. These original #636 capabilities and owner-specific tests
remain necessary; no new public execution or mutation authority is inferred.

Evidence: [pure SDK contract and isolated imports](../../tests/architecture/runtime_contracts/test_consumer_agency_contract.py),
[actual neutral member admission, scopes, capacity, typed descriptor and
lifetime tests](../../tests/runtime/bindings/test_consumer_agency_admission.py),
and existing [record owner commit regressions](../../tests/runtime/bindings/test_consumer_record_journal.py).
