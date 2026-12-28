# Nivesa · Guide

What each page shows, how the ledger is stored, and how to configure, back up and migrate it.
The [README](../README.md) is the overview; this is the detail.

## What You See

Nivesa wears the **Graphite** design system of the Tattva / Nishkarsh terminals, ported exactly:
Paper (light, default) and Slate (dark) appearances, Inter for prose and JetBrains Mono for every
number, colour that always carries a meaning (green income and gains, red losses, amber caution,
cobalt the system's voice), flat hairline panels, and one component per job. Nothing is collapsed
into a drop-down: messages and caveats appear in the notice rail under the command bar.

**The shell, on every page:** a tape of the next projected coupon and principal payments → the
command bar (the book, its cost, weighted yield to cost, duration, positions, as-of, and a chip:
CURRENT, or how many bonds have matured without their redemption recorded) → the notice rail
(form results, positions maturing within 30 days, matured-but-unredeemed bonds, calls and puts within
30 days, a collector that has not run) → the page. **The rail** holds the pages and the controls:
Session (Refresh, and Sign out when a password is set) → Appearance.

### How every page reads (3.13.0)

One set of rules, applied on every page, so a reader learns the app once:

1. **Question, then answer.** A page that reads the book is titled by its question (*Maturity — When
   Does Capital Come Back?*); a page that changes it is titled by its action (*Record Transaction*). The
   line under the title is the answer, in the book's own figures, not a description of the page.
2. **Glance, then evidence.** The cards give the few numbers to take away; each section below has a
   header with its own answer, then its table or chart. A panel never repeats the header above it: its
   context line reads SCOPE · count · order (`ALL ACCOUNTS · 84 positions · largest cost first`).
3. **Rules and sources last.** How a figure is worked out, and which source it came from, is the note
   at the foot of the section — never in the way of the answer.
4. **One way to write a number.** Rupees in full in tables and wherever they are checked against a
   document (tax, coupons, a contract note); short (₹3.08 Cr, ₹82.45 L) on cards and in sentences.
   A percentage carries its % in the cell, never in the header; a price is per 100 of face (98.81);
   years read 2.10y; a missing figure reads —; a negative figure carries the typographic minus.
5. **One way to write a date.** 24 Dec 2026 — in tables, cards, sentences and notices alike, a date
   carried through from a source included.
6. **Colour carries meaning.** Green is good or income, amber is caution, red is broken or a loss,
   blue is the system's voice; nothing is coloured for decoration.
7. **Data first, the hand second.** A field a source publishes is filled from it and named with its
   source; the hand corrects it and enters what no source gives. A source never changes the ledger by
   itself: Terms Check and What the Sources Hold show the differences, and the user decides.
8. **Every input explains itself** — its unit, and what happens on save — in its help.
9. **Account filters** sit in a strip directly above the table or chart they filter; the cards above
   count the whole book.
10. **Columns in the order of the job (4.10.0).** What the row is first: Issuer · ISIN for a holding, the
    date for a table ordered by time; then whose (Acct). Next, the figure or the reason the table is opened
    for: on Coupons the interest and the interest after TDS, held against the bank; on Issuers the weight; on
    the Watch List why; on Market Value the value, cost and gain; on Options Ahead the notice dates. Then what
    explains that figure, and last what is only looked up (type, source, units, notes). A long sentence wraps,
    so it does not push the figures out of view. One name per field: Face, Cost, Yield to cost, Annual income,
    Days left, Acct (one account) or Held in (several).
11. **No dead ends (3.14.0).** An empty page says why and links to the page that fills it; a page that waits
    for the collector says so in one sentence, the same everywhere; a save says, in words, what was saved and
    links to where it now shows. A count reads "1 account", never "1 accounts".
12. **A notice is read once,** under Today on the Overview, and on no other page.
13. **Sections run from the general to the detail:** the answer, the figures, the overview, what is near, the detail.
    What is in use stands above the form that changes it; a filter stands above exactly what it filters.
14. **A chart's unit fits its figures:** ₹ lakh for a book of lakhs, ₹ thousand below one lakh.

### The pages

| Section | Page | What it answers |
|---|---|---|
| — | **Overview** | What do we hold, and what does it earn? Cost, yield, income, duration; what needs doing today; capital by account; where the book sits by maturity. |
| Analytics | **Positions** | What exactly do we hold? Every position, with export. |
| | **Cashflows** | What comes in, and when? Coupons and principal month by month, and every payment in the next twelve months. |
| | **Maturity** | When does capital come back? The ladder, the cash each account gets back, call and put dates ahead, and every bond by final maturity. |
| | **Issuers** | Where is the book concentrated? Issuer and group weights, credit quality and sectors. |
| | **Market Value** | What would the book fetch? Each position at the newest platform price. |
| | **Tax Report** | Interest, TDS and gains by financial year. |
| Watch | **Watch List** | What needs attention? Every bond meeting a watch reason — from the book and from the sources — what changed, and whether each source answered. |
| | **Ratings** | What is each bond rated today? The rating in use, where it comes from, and an override, flagged once an agency changes its rating after it. |
| | **Issuer Health** | Are the issuers still sound? Each held issuer's SMEST report against the policy's checks. |
| | **Terms Check** | Does the ledger match the sources? Coupon, maturity and frequency against NSDL, the interest day against SMEST; each difference, for review. |
| Invest | **Pick** | With ₹X for an account, what to buy under the policy, and the book before and after. |
| | **Candidates** | What could we buy today? Every monthly SMEST offer against every check. **Refresh offers**, here and on Pick, reads SMEST again between the two daily runs. |
| | **Policy Monitor** | Is the book within policy? Every limit and target, and the policy's numbers. |
| Operations | **Record Transaction** | A buy, sale or principal repayment, with the day's SMEST offer for reference; scheduled repayments to tick off against the bank statement. |
| | **Add Security** | A new bond, filled from its ISIN (SMEST) and checked by hand. |
| | **Import Statement** | A platform's cashflow statement, checked against the book before it is applied. |
| | **Coupons** | Did the interest arrive? Tick coupons against the bank statement, then say what happened: received, or did not come. Your sign-off and the day the money came are kept apart, and so are the interest before tax and the bank credit. |
| Records | **Ledger** | Every transaction, filtered, with CSV and Excel export. |
| | **Edit Transaction** | Correct or delete one entry. |
| | **Securities** | The master, with the rating entered and the rating in use. |
| | **Edit Security** | Correct a bond's terms, beside what SMEST and NSDL hold. |
| | **Audit Trail** | Who changed what, newest first. |

## Database Schema

Nivesa uses SQLite with three book tables and the audit trail:

### `securities` — Bond Master
| Column | Type | Description |
|--------|------|-------------|
| bond_id | TEXT PK | UUID |
| issuer | TEXT | Issuer name |
| isin | TEXT UNIQUE | ISIN code |
| maturity_date | TEXT | ISO date |
| frequency | TEXT | Monthly/Quarterly/Semi-Annual/Annual |
| coupon_rate | REAL | Decimal (0.10 = 10%) |
| face_value | REAL | Per unit |

### `transactions` — Immutable Ledger
| Column | Type | Description |
|--------|------|-------------|
| transaction_id | TEXT PK | UUID |
| bond_id | TEXT FK | References securities |
| account | TEXT | Account name |
| trade_date | TEXT | ISO date |
| transaction_type | TEXT | Buy/Sell/Interest_Receipt/Principal_Repayment |
| units | REAL | Positive=buy, negative=sell |
| price | REAL | Per unit |
| amount | REAL | Total cash amount |
| notes | TEXT | Optional |

### `security_metadata` — Extended Attributes
| Column | Type | Description |
|--------|------|-------------|
| bond_id | TEXT PK/FK | References securities |
| bond_type | TEXT | NCD/Corporate/Government/SDL/etc. |
| credit_rating | TEXT | AAA through D, or Unrated |
| day_count | TEXT | 30/360, Actual/365, etc. |
| sector | TEXT | Financials, Infrastructure, etc. |
| listing | TEXT | Unlisted/NSE/BSE/Both |

### `redemption_schedule` — Contractual Principal Instalments
One row per instalment a bond is due to pay, from its offer document or the platform it was bought on.
With it, the bond's **interest day** (`bond_terms.coupon_day`: the day of the month interest is paid, 1-30
or 31 = month-end; none = the maturity date's day). Interest is projected the way issuers pay it: each
period's actual days over the days in the payment's year (Actual/Actual — 366 in a leap year), from the
issue date, on the bonds held on each date. Both are entered as **Payment terms** with the bond on
**Add Security**, or later on **Edit Security**. The schedule: lines of `date, ₹ per bond`, or N
equal instalments. Leave it empty for a bond that repays its whole face at maturity. The instalments
still to come may not add up to more than the bond's current face (any rest is repaid at maturity), so a
bond added part-way through its life takes its whole schedule, the instalments already behind it
included.

| Column | Type | Description |
|--------|------|-------------|
| schedule_id | INTEGER PK | Increasing |
| bond_id | TEXT FK | References securities |
| due_date | TEXT | ISO date (unique per bond) |
| principal_per_unit | REAL | Rupees per bond, against the face at issue |
| source | TEXT | Where the schedule came from |

With a schedule, the bond's projected principal, yield to cost and duration follow it; without one, the
principal is projected at maturity (or on the pattern of repayments already recorded). An instalment
whose date has passed with no repayment recorded (within 20 days) for an account that held the bond
then is shown in the notice rail and on **Record Transaction**, to be ticked against the bank statement and
recorded, each through the same face step-down and balance check as the form. One instalment credited to
several accounts within 20 days steps the face down once.

### `audit_log` — Append-only Change Record
Written by triggers on the three tables above; UPDATE and DELETE on it are refused.

| Column | Type | Description |
|--------|------|-------------|
| audit_id | INTEGER PK | Increasing |
| changed_at | TEXT | UTC, ISO 8601 |
| table_name | TEXT | securities / transactions / security_metadata |
| action | TEXT | INSERT / UPDATE / DELETE |
| row_id | TEXT | bond_id or transaction_id |
| old_row · new_row | TEXT | The row before and after, as JSON |

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `NIVESA_DATA_DIR` | `data` | Base directory for database and logs |
| `NIVESA_PASSWORD` | *(unset)* | Sign-in password, asked for on the sign-in screen; or `[auth] password` in Streamlit secrets. Unset = open |
| `NIVESA_STORE_REPO` · `NIVESA_STORE_TOKEN` | *(unset)* | The private store; or `[storage] github_repo` / `github_token` in secrets |
| `NIVESA_STORE_PATH` · `NIVESA_STORE_BRANCH` | `portfolio.db` · default branch | Optional: where in that repository |

### Streamlit Config

Server settings and the Paper / Slate theme blocks are in `.streamlit/config.toml`; the in-app appearance switch lives at the foot of the rail.

## Backup and Recovery

**Hosted with `[storage]`** (see the README, *Keeping the ledger*): every change is a commit in the
private repository, so its history is the backup. To restore, open `portfolio.db`'s history there,
revert to the state you want (or upload that version), then reboot the app.

**Local only:**
```bash
cp data/db/portfolio.db data/db/portfolio_backup_$(date +%Y%m%d).db
```

## Migration from Nivesh v1

Nivesa v2 is fully backward-compatible with the original `portfolio.db`. On first run, it:
1. Detects existing `securities` and `transactions` tables
2. Creates the new `security_metadata` table
3. Auto-populates metadata rows for all existing securities (default: NCD, Unrated)
4. No data loss — your existing transactions and securities are preserved

Run `streamlit run app.py` against your existing `portfolio.db`.
