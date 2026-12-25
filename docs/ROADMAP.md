# Roadmap

One line per phase. Details, evidence and acceptance criteria live in the linked spec; IDs point to its findings.

## Customer journey

Spec: [Customer journey review](superpowers/specs/2026-12-19-customer-journey-review.md)

| Phase | Outcome | Findings | Status |
|---|---|---|---|
| 1 | Nobody pays or asks and hears nothing | T-01 to T-06, B-01, B-02, S-01, S-02, N-01, X-01 to X-04 | Released in v1.23.0; live checks moved to the final phase |
| 2 | Buy and top up without starting over | B-03 to B-06, T-07 to T-11, N-02 | Released in v1.24.0; live checks in the final phase |
| 3 | Clearer services and self-service | S-03 to S-08, B-07, B-08, N-03, N-04 | Released in v1.24.0; live checks in the final phase |
| 4 | New capabilities | S-09 to S-11, T-12, X-05 | Released in v1.24.0; live checks in the final phase: [design](superpowers/specs/2026-12-20-customer-journey-phase-4.md). B-09 (online payment) dropped by the owner |

Every phase gets a security review before merge. Update **Status** when a phase starts or ships.

## Orders, payments and accounting

Spec: [Orders, payments and accounting review](superpowers/specs/2026-12-22-orders-payments-accounting-review.md)

| Phase | Outcome | Findings | Status |
|---|---|---|---|
| 1 | The books cannot be broken: adjustments instead of delete | A-01 to A-11, O-01, O-02, O-09, P-01, P-04, U-05 | Released in v1.25.0; [plan](superpowers/plans/2026-12-22-ledger-corrections.md) |
| 2 | Complete order handling: take payment, edit, refund completed orders | O-03 to O-08, O-10 to O-12, U-01 to U-04 | Released in v1.25.0; [plan](superpowers/plans/2026-12-22-order-handling.md) |
| 3 | Accounting views: statement, money report | P-02, P-03, P-05 to P-07 | Released in v1.26.0; [plan](superpowers/plans/2026-12-22-accounting-views.md) |
| 4 | One consistent panel | U-06 to U-08 | Released in v1.26.0; [plan](superpowers/plans/2026-12-22-one-consistent-panel.md) |

## Hosts and inbounds

Spec: [Merged inbounds and host setup](superpowers/specs/2026-12-24-merged-inbounds-design.md)

| Phase | Outcome | Findings | Status |
|---|---|---|---|
| 1 | Safe reading from x-ui and a connection test that says what is wrong | H-05, H-06, H-08 | In review: [plan](superpowers/plans/2026-12-24-safe-host-reading.md) |
| 2 | Inbounds and Inbound Configs are one entity; customers' links stay the same | H-01 | Built, not merged: [plan](superpowers/plans/2026-12-25-one-inbound-entity.md) |
| 3 | Correct links for today's four types, following x-ui | H-02, H-03 | Approved |
| 4 | New host form: connect, pick several inbounds, save; turning a host off turns off its inbounds; safe removal | H-04, H-07 | Approved |
| 5 | More types: Shadowsocks 2022, Hysteria 1 and 2, TUIC, MASQUE, MTProto | H-09 | Approved |
| 6 | All 14 x-ui types: WireGuard, AmneziaWG, HTTP, Mixed, Tunnel, TUN | - | Approved |
| 7 | Old table and columns dropped; live checks | - | Approved |

## Docker and full CI/CD

Spec: [Docker and full CI/CD](superpowers/specs/2026-12-24-docker-cicd-design.md). Plan: [implementation plan](superpowers/plans/2026-12-24-docker-cicd.md)

| Stage | Outcome | Findings | Status |
|---|---|---|---|
| 1 | Failing code or migrations cannot be merged | C-01, C-03, C-09, C-10 | Released in v1.28.0 |
| 2 | The project runs in Docker | C-08 | Released in v1.28.0 |
| 3 | One approval deploys a tested release, with backup and recovery | C-02, C-04 to C-07 | Released in v1.28.0. Deployment is switched off until the server's secrets are set |
| 4 | The live server runs on Docker | | Done on 2026-12-25 |
| 5 | `install.sh` and the zip are gone | | In the version after v1.28.0 |
