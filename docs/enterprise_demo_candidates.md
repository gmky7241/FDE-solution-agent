# Maple demonstration account candidates

Status: discovered from live `ENTERPRISE_SERVICING_DB` queries on the reviewed setup connection. These identifiers are test fixtures only. They are not hardcoded into agent business logic.

Ticket counts and statuses are the loaded dataset snapshot. No customer stories or expected answers were generated.

## 1. Active customer with multiple open tickets

| Field | Value |
|---|---|
| Account | `ACC-002` |
| User | `USER-004` |
| Account type / status | customer / active |
| User status | active |
| Reporter tickets | 799 |
| Open tickets | 12 |
| Solved tickets | 787 |
| Tickets with public comments | 267 |

Limitation: open-ticket count uses current `STATUS`, not reconstructed history.

## 2. Customer with resolved tickets and public conversations

| Field | Value |
|---|---|
| Account | `ACC-002` |
| User | `USER-004` |
| Sample ticket | `TKT-432119` |
| Sample status | solved |
| Public comments on sample ticket | 7 |
| Reporter public comments | 294 |

Limitation: customer retrieval returns public comments only.

## 3. Customer with a product issue covered by knowledge articles

| Field | Value |
|---|---|
| Account | `ACC-129139` |
| User | `USER-206959` |
| Reporter tickets | 20 |
| Sample ticket | `TKT-340920` |
| Sample subject | Invoice notice goes to the previous recipient in the production account |
| Sample status | solved |
| Title-overlap public articles | `ART-003`, `ART-016`, `ART-017`, `ART-019` |

Limitation: article overlap is discovery evidence only. Retrieval tools do not infer ticket-to-article relationships.

## 4. Customer with insufficient support history

| Field | Value |
|---|---|
| Account | `ACC-008` |
| User | `USER-056` |
| Account type / status | customer / active |
| Reporter tickets | 0 |

## 5. Two reporters belonging to the same organization

| Field | Value |
|---|---|
| Account | `ACC-001` |
| Reporter A | `USER-003`, 417 tickets, 11 open |
| Reporter B | `USER-061`, 388 tickets, 0 open |
| Reporter B sample ticket | `TKT-430867` |

Limitation: membership in `ACC-001` does not grant `USER-003` access to `USER-061` tickets.

## 6. Customers belonging to different organizations

| Field | Value |
|---|---|
| Left | `ACC-001` / `USER-003`, sample ticket `TKT-001` |
| Right | `ACC-002` / `USER-004` |

Limitation: cross-account ticket access must return unavailable.

## 7. Record containing conflicting or unreliable evidence

| Field | Value |
|---|---|
| Ticket | `TKT-119` |
| Account / reporter | `ACC-013` / `USER-059` |
| Status | open |
| Flags | `TEMPORAL_TRANSCRIPT`, `CROSS_TICKET_CITATION` |
| Related flags | `TKT-128`, `TRN-001`, `TRN-003` |

Verified source facts: `TKT-119` description cites `TKT-126`, which belongs to `ACC-005`. `TRN-001` and `TRN-003` remain unreliable.

## 8. Authorized transcript candidate

| Field | Value |
|---|---|
| Transcript | `TRN-002` |
| Account | `ACC-001` |
| Title | Account Check-in |
| Call date | 2026-02-12 |
| Visibility | external |
| Reliable historical evidence | true |
| Sample active customer user | `USER-003` |

Limitation: transcript retrieval is not granted to `ENTERPRISE_SERVICING_APP_ROLE` in this milestone.

## Additional verification fixtures

- Internal comment `MSG-004` on `TKT-019`, account `ACC-001`, reporter `USER-003`.
- Pagination reporter `ACC-002` / `USER-004` with 799 tickets.
