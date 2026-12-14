# Kalshi API notes

**Hosts:**
- prod: `https://api.elections.kalshi.com/trade-api/v2`
- demo: `https://demo-api.kalshi.co/trade-api/v2`

Requests are signed with RSA (key ID + private key).

## RFQs and quotes (combos)

- **Only one open RFQ per market.** Creating another, for example a sell RFQ while the
  buy RFQ is still open, fails. `replace_existing` gives the `expired` error.
- **Accepting:**
  - `accepted_side="no"` **buys** combo YES;
  - `accepted_side="yes"` sells YES, i.e. you end up NO.
- **After an accept:** the maker has about **3s to confirm**, and execution takes about
  1s. A maker can cancel instead; the bot sees status `cancelled` and holds nothing.
- **Quote statuses:** open, accepted, confirmed, executed, cancelled.
- **Quote expiry:** there is no expiry field, only `created_ts` and `updated_ts`. Quotes
  older than about 1s often fail to accept, with `expired` or `quote_timed_out`.
- **Price fields:**
  - the quote's `yes_bid_dollars` at accept time can differ from the actual fill price;
  - check `/portfolio/fills` (fields `yes_price_dollars`, `count_fp`, `fee_cost`).

## Markets and data

- **15-minute series:** `KXBTC15M`, `KXETH15M`, `KXXRP15M`, … Market tickers look like
  `KXXRP15M-26DEC120930-30`.
- **Settlement:** `floor_strike` is the strike and `expiration_value` the final value, and
  the result is `yes` or `no`.
- **Public trade history:**
  `GET /markets/trades?ticker=…&min_ts=…&max_ts=…&limit=1000&cursor=…` needs no
  authentication. It is useful for proving what really happened second by second.
- **Candles:**
  - batch: `/markets/candlesticks?market_tickers=…`;
  - before the archive cutoff (Oct 11): `/historical/markets/{ticker}/candlesticks`,
    one market at a time, and heavily rate-limited.
- **Weekly maintenance:** Thursday 3–5 AM ET. No trading.
- **Fees:** 0.07 × P × (1 − P) per contract, rounded per fill.
- **Balance:** `/portfolio/balance`. The bot reads the shard balance for the combo
  collection (`fund_shard`).
