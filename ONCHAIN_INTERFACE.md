# On-chain interface for the escrow program

`pipeline/chain_layout.py` is the source of truth. This page summarises what the Anchor program must do for `pipeline/chain_reader.py` to read it. Integers are little-endian Borsh. Pubkeys are 32 bytes. Each discriminator is the first 8 bytes of `sha256("<namespace>:<Name>")`, which is what Anchor generates.

## Accounts

**Raise** (`account:Raise`). These fields come first, in this order. More fields may follow.

| Field | Type |
|---|---|
| share_mint | Pubkey |
| vault | Pubkey |
| status | u8: 0 open, 1 succeeded, 2 failed, 3 cancelled |
| seq | u64: commits and flags so far |
| last_flag_seq | u64 |
| finalize_after | i64 |
| event_count | u64: events emitted so far |

**Commitment** (`account:Commitment`). Seeds: `["commitment", raise, seq as u64 LE]`.

| Field | Type |
|---|---|
| raise | Pubkey |
| seq | u64 |
| investor | Pubkey |
| amount | u64 |
| settlement | u8: 0 pending, 1 claimed, 2 refunded |

- `withdraw` closes the commitment account.
- `claim_shares` and `refund` set `settlement` and leave the account open.

**Vault:** a token account for the config's stablecoin, whose owner is `config.program_address`.

**Share mint:** a Token-2022 mint.
- It carries exactly these extension types: 9 NonTransferable, 12 PermanentDelegate, 18 MetadataPointer and 19 TokenMetadata.
- `config.program_address` holds mint authority until the last claim.
- Shares are minted to each investor's own token account.

## Events

Every instruction does two things:
- It increments `raise.event_count`.
- It emits exactly one event with `emit!`.

Every event starts with the same two-field header:
- `raise: Pubkey`
- `event_number: u64`, which is the new `event_count`

The body follows the header, with fields in this order:

| Instruction | Event | Body |
|---|---|---|
| init_raise | `RaiseInitialized` | now i64, signer, then config: operator, issuer, registrar, program_address, stablecoin, credential, target u64, hard_cap u64, per_investor_cap u64, share_price u64, deadline i64, closing_window i64, closing_window_withdrawals u8 (0 everyone, 1 covered only). Then the mint as seen at init: extension types `Vec<u16>`, supply u64, mint_authority `Option<Pubkey>`, permanent_delegate |
| commit | `Committed` | now i64, seq u64, investor, amount u64, attestation credential, attestation subject, attestation expires_at i64 |
| withdraw | `Withdrawn` | now i64, seq u64, signer |
| flag_material_change | `MaterialChangeFlagged` | now i64, seq u64, signer |
| finalize | `Finalized` | now i64 |
| claim_shares | `SharesClaimed` | seq u64 |
| claim_proceeds | `ProceedsClaimed` | none |
| refund | `Refunded` | seq u64 |
| cancel | `Cancelled` | signer |

Rules:
- `now` is `Clock::get()?.unix_timestamp`.
- Commit and flag events carry the `seq` they took.
- `event_number` runs 1, 2, 3 … with no gaps.

## What the reader checks

- **Cluster:** the endpoint's genesis hash matches the expected cluster.
- **History:** it is read from `getSignaturesForAddress(raise)` at finalized commitment.
  - Failed transactions are skipped.
  - Events count only if the program's own invocation logged them.
  - Any truncated log is an error.
- **Complete history:** event numbers must be exactly 1 to `event_count`. If any are missing, read the raise from an archival RPC node.
- **Sequence numbers:** commit and flag events must carry 1 to `seq` in order.
- **Stable state:** the state is read before and after the history and must be the same both times.
- **Vault:** it holds the stablecoin and is controlled by `program_address`.
- **Share balances:** these come from `getProgramAccounts` on Token-2022, filtered by mint. Some public RPC endpoints restrict this call, so use a provider that indexes token accounts.

## Usage

```
python -m pipeline.chain_reader <rpc_url> <program_id> <raise_address> [--mainnet]
```

The command prints:
- every instruction with an explorer link;
- whether the raise ran exactly as the escrow model says.

For Phase 0, read two devnet raises: one that succeeds and one that is cancelled and refunded. Pass both readings to `demo_evidence` and every instruction is covered.
