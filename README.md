# Detour Window

An offline, auditable graph router for a single local day. A path may be
open when you enter and closed before you finish crossing. The router checks
the full traversal, verifies optional step-free and covered requirements,
and moves the wait back to an earlier allowed stop when necessary.

```sh
python route.py demo.json --date 2027-05-22 --from square --to gallery --at 10:05 --by 10:30 --step-free --covered
python -m unittest -v
```

The fictional walk waits at the square until 10:08, enters the no-wait ramp
at 10:15, and reaches the gallery at 10:19. The shorter gate closes at
10:10; a 10:05 departure can't cross it in time. An unconstrained shortest
path can choose stairs; simply picking the first open passage can run past
its closing time. No real map, route or accessibility guarantee is provided.

## Input

Python 3.10+, standard library only. Start with the example schema. Nodes
declare whether waiting is permitted. Directed edges declare whole-minute
lengths, sorted nonoverlapping local open intervals, explicitly verified
status, access, shelter and a caller-supplied evidence ID. Every edge requires
a window; no window means closed. Adjacent intervals are treated as continuous.
Unknown edges are excluded, not guessed. In strict modes only explicitly
covered or step-free edges qualify. Exit 0 means a route in the supplied
snapshot; exit 1 means no supported route, wrong date or search limit; exit 2
means unusable input. A blocked result does not prove the physical route
doesn't exist.

Coordinates, live notices, motor traffic, time-zone/daylight-saving
conversion and real navigation are outside scope. Only use a prepared
snapshot for a normal single local calendar day, not a clock-transition
day. No networks, user location, external maps, routing service or API keys.
Treat source identifiers as references, not proof that an authority verified them.
Up to 500 nodes, 2,000 edges, and a maximum of 50,000 search states and 250,000 edge checks.

[OpenTripPlanner](https://docs.opentripplanner.org/en/latest/) is a broader
server for transit and multi-modal routing. This tool does not replace it;
the tested difference here is an offline local graph with an explicit
no-wait connection, closure evidence, and fail-closed options. No universal
performance or feature comparison is claimed.

MIT · walker512
