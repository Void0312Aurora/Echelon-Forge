# `src/systems/systems` Boundary

This directory is a historical directory for platform system runtime, containing system logic such as command link, data link, EW, navigation, sensor, sonar, track manager, logistics, etc. The directory name is broad and should be renamed later, but no behavioral moves will be made before the freeze.

The current platform-system runtime supports air/naval contact and communication
flows, but it does not provide a full ground sensing, fires, or land C2 runtime.

## Sensor scan publication

[`sensor_system.cpp`](sensor_system.cpp) owns SensorSystem's complete matched
population of inline/mounted scan clocks and ContactList memory. It captures local
inputs and prior targets before calling the configured ISensorModel, prepares
cadence decisions, merged detections and expiry privately, then rechecks the model
pointer and local inputs/targets before publishing clock scalars and swapping
contact vectors without further allocation or callbacks. Missing-model skips,
inline/mounted ordering, range/radar/strength/recency precedence and memory laws
are retained. Consumed scan configuration and produced detections must be finite.

A failed callback or stale local source latches owner failure while allowing Flecs
to finish cleanup. Kernel retry, native state export/restore and admitted direct/
trace entrypoints stay fenced until episode reset; reset during a scan is rejected.
The healthy clocks/contact history continue through the existing native component
codec into an independent receiver. This does not add SensorSystem to the manual
exact-trace inventory or transfer private model state.

This is **not** a transaction over arbitrary model effects, target-world inputs,
RWR/ESM emission records, environment services, sonar, track management or damage.
The default model's existing RWR/ESM side effects remain observable even if a later
scan fails; they are not rolled back. The finite/currentness checks do not confer
new sensor fidelity, rights, spatial partition or general State guarantees.

## Allowed

- Flecs tick/update logic for platform systems.
- Read/write access to state components in `components/systems`.
- Per-frame state advancement related to sensor/data-link/track-management models.
- Sonar/acoustic and other naval-aware platform-system ticks when they remain within this historical platform-system boundary.

## Prohibited

- Adding new physics, combat, visual, or mission episode logic.
- Defining components or DTOs.
- Having batch runtime, facade, or Python binding.
- Native ground-domain platform runtime ownership before the split is defined.

## Migration Notes

Candidate renaming in the future:

- `src/systems/platform`
- `src/systems/avionics`
- `src/systems/mission_systems`

Before renaming, new files must express the specific business domain in the file name, avoiding continued use of generalized naming.
