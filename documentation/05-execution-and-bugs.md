# Execution logic and bugs

## Buying a combo (`buy_combo`)

1. Create the combo market for the chosen legs, then create an RFQ for `stake` dollars.
2. Log each quote once, with its age. A quote is acceptable if its cost is between
   `max(0.01, fair − MAX_COMBO_DISCOUNT)` and **`MAX_COMBO_COST` (0.99)**.
3. After the first acceptable quote, wait `QUOTE_COMPETE_SECONDS` (0.3s) for cheaper ones.
4. Accept the cheapest one with `accepted_side="no"`. On Kalshi, accepting "no" is how you
   **buy combo YES**; accepting "yes" sells YES (confirmed on demo).
5. If the accept fails with `expired`, `quote_timed_out`, `not_found` or 404, re-read the
   quotes and try the next-cheapest, up to `ACCEPT_ATTEMPTS` (3). Any other error closes
   the RFQ and raises.
6. After accepting:
   - the maker has about 3s to confirm, and execution takes about 1s;
   - read the quote and the position, with retries and tolerating errors;
   - delete the RFQ;
   - if the position turned out to be NO (wrong side), stop the bot.
7. Possible results: `executed`, `no_acceptable_quote` (with `best_quote` and
   `best_premium`), `cancelled` (the maker didn't confirm; position 0),
   `quotes_expired`, `no_position`.

**Typical timing (Dec 12):**
- scan 0.5s;
- plan 0.3s;
- create combo + RFQ 0.9s;
- quote competition 0.4s;
- accept → filled 5.2s;
- **about 7.4s of the 60s window in total**.

## Monitoring and cash-out (`monitor`, `cash_out`, `rfq_sell`)

- **Watching:** every second, read all legs in one `get_markets` call (about 40 ms) and
  price each leg on its side (mid). A leg below `EXIT_BELOW` on `EXIT_CONFIRM_CHECKS` (2)
  checks in a row triggers a cash-out. A check with no data neither counts nor resets.
- **Cash-out:** first an IOC sell at any price; combos rarely have a book, so this rarely
  fills. Then `rfq_sell` for whatever is still held.
- **`rfq_sell`:**
  - It deletes the stale buy RFQ first (only one RFQ per market is allowed).
  - Each try offers the current position, waits up to 3s for quotes, accepts the
    **highest** bid, and polls the position for 6s.
  - It retries only if the maker cancelled. An unclear outcome stops it, to avoid
    overselling.
  - It always closes the RFQ.
- **Reporting:** `held`, `sold` and `remaining` come from re-reading the position.
  `CASH-OUT INCOMPLETE` is logged if anything is left.

## Bugs found and fixed

| Bug | Symptom | Fix |
|---|---|---|
| Sell RFQ rejected `expired` | First overnight cash-out failed; position was held | Close the buy RFQ before creating the sell RFQ; retry |
| Quote expired before accept | 5 of 9 accepts failed `expired` on Dec 11 (5 `error` results) | Compete wait 1.5s → 0.3s; retry the next-cheapest quote; read the position tolerantly |
| `stake_from` float rounding | $19.99 staked as $19.98 | `round(…, 6)` before `floor` |
| Wrong-side check on unreadable position | Could stop the bot after a network blip | Run the check only if the position was read |
| Monitor crashed on network errors | `requests` exceptions weren't caught | Catch `KalshiError` and `RequestException` |
| `.env.live` lacked a trailing newline | An appended setting joined the previous line | Check `tail -c1` before appending |
| `pkill -f` pattern | Killed the session's own shell, twice | Only kill exact PIDs |

## Known reporting issue (not fixed)

The cash-out log line `RFQ cash-out accepted at X` shows the quote's price **at accept
time**, not the fill price. On Dec 13 it logged 0.5210, but Kalshi's fills show the sale
went through at **0.7490**. Use `/portfolio/fills` for true prices. The balance was right;
only the log line was misleading.
