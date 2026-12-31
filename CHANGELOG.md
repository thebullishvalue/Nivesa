# Changelog

All notable changes to **Nivesa** are documented in this file.

The format is based on [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

---

## [4.16.1] — 2026-12-31
### Fixed
- **The calendar's empty squares are empty again.** The days before the 1st and after the month's last were each drawn in a
  blue box, from 29 December. Only the highlighted day has a ring now.

## [4.16.0] — 2026-12-30
### Changed
- **The app opens in Slate.** It is the default in every app of the family, first on the switch, and what the browser draws before the page.
  Paper is one press away and stays chosen in the browser that chose it.
- **The look an earlier version kept is not used.** The old default was written down for everyone, chosen or not, and
  would have hidden the new one. Whoever wants Paper chooses it once more.

### Fixed
- **A number box's − and + are seen in both looks when they are off,** at the end of the box's range. They took their
  colour from the browser's own theme and were lost on the look that theme is not. A heatmap's ticks and
  the loading ring took theirs there too.

## [4.15.0] — 2026-12-29
### Changed
- **A page changes in one cut.** Each change went through an empty screen, with the footer thrown up it and the parts of the new page
  arriving one by one; the appearance changed in as many stages. Now the old picture stays until the new one is drawn,
  then gives way to it. Nothing fades or slides.
- **The menu marks a page at the press,** not when the server answers.
- **Nothing is washed out while it works.** A slow press faded the page to a third and back. It stays as it is; work past half a second
  is said by one still line at the top edge.
- **The first picture is light.** The app opened white, then black, then light.
- **A chart costs the browser far less to draw.** Some of the stylesheet's rules made it re-read the whole page for every label.
  They are written another way and look the same.
- **The appearance is changed by one drawing of the page.** Each press drew it twice, first in the old colours.
- **Less is sent.** The stylesheet goes without its notes, near half of it, and what the server sends is compressed.
### Fixed
- **A number being typed is not covered** by "Press Enter to submit form".

## [4.14.1] — 2026-12-29
### Changed
- **The band at the top shows more than one thing.** Beside the book at cost it now gives the yield to cost.
  On a phone they stand on two short lines.
### Fixed
- **The footer stays in one place.** It stood wherever the page ended, so on a short page it was part way up the screen. It now
  rests at the bottom of the screen there, and at the end of a longer page.

## [4.14.0] — 2026-12-29
### Added
- **The band at the top says where you are.** With the sidebar folded it was empty. It gives the page's name, and once the
  summary bar has scrolled away it shows the scope, the book at cost and what needs attention,
  with a button back to the top. On a phone it keeps to what fits; a warning goes first.

## [4.13.9] — 2026-12-29
### Fixed
- **The name at the top of the sidebar has one shape in every app of the family:** the name, then one line under it. That
  line was in wide capitals, broke in two on most sidebars, and came within 5px of the « button. It now gives the
  name in its own script and what the app is; on a tablet's narrow sidebar, the script alone.
- **The « is in the middle of its button.**

## [4.13.8] — 2026-12-28
### Fixed
- **The note behind the small ? on a card is whole on a tablet and a desk too.** 4.13.4 cured the phone alone: the first card's note still ran
  up to 33px under the sidebar. A note is now a little wider than its card, wherever the card stands.

---

## [4.13.7] — 2026-12-28
### Fixed
- **Every chart says what it shows, in words.** Each caption, axis, legend, hover and footnote was read against the code. No figure changed.
  - The time bands read "0–3 months", "1–2 years", "Over 5 years"; they were "0-3M", "1-2Y", "5Y+" on Overview's and Maturity's charts and in
    Maturity's table. Under Maturity's bars, "months" and "years" stand once under the bars they are said of, so a phone has room for them.
  - Maturity's axis says it is principal, not "₹ lakh" alone, and its hover names the percentage: the bar's share of all the principal shown.
  - Cashflows says that this month's bar counts only what is still to come in it.
  - "Cost basis" is "cost" on Overview's chart and table, as on the cards; Cashflows' legend reads "Coupons".

## [4.13.6] — 2026-12-28
### Fixed
- **Every card says what its figure is.** Each label was read against the code behind it. These were not so:
  - "Calls and puts in 30 days" on Watch also counted options months away whose notice date is near: "Calls and puts near", by date or notice;
  - "Changes logged" stopped at the 300 the table shows, and so did the heading above it: both count every one, and a table cut short says so;
  - "Received … to date" on Positions is interest worked out, not confirmed: "Interest to date". Coupons has what was confirmed.
- **The figure at the head of every page has a name**: "Book at cost". It had none.
- One figure, one name: the book's cost is "Total Cost" on Overview and Positions, which had "Total Invested (Cost)" and "Cost Basis", and
  duration is "Duration" everywhere.
- "(WA)", "CF", "12M", "Avg", "Top-5", "Unredeemed" and "Overrides" are written out. "Reports as of" is "Newest report", as older ones are counted too.
### Added
- A note on the expected-loss yield and purchase floor cards.

## [4.13.5] — 2026-12-28
### Fixed
- **Every column heading says what is under it.** Each was read against the code that fills it. No figure changed.
  - Cashflows headed the interest in rupees "Coupon", which is a rate on every other page: it reads "Interest".
  - Tax headed the count of coupons still to come "Of which projected": "Of which to come".
  - Prices per 100 of face say so on Market Value, Candidates and Pick; the Ledger's stays "Price per unit".
  - "Weight" is "Share of cost" on Overview and Issuers, as Policy's shares are of face and the two differ.
  - One bond's own coupon is no longer called an average, and the averages are called that, not "(WA)".
  - "ELY" is "Expected-loss yield"; "Acct" is "Account"; the rating's columns have one name on Ratings and Securities.
  - The audit trail's "On" read as a date: "Record".
- **The downloaded files use the same headings.** The positions file called yield to cost "YTC", the usual short form of yield to call, and interest
  worked out to date "Interest Received". The ledger's CSV had the database's names and its Excel file a third set. The audit trail's file
  says its times are UTC; the page shows IST.

## [4.13.4] — 2026-12-28
### Fixed
- **Every help text is plain and true.** Each "?" and card note was read against the code it describes. These said something that was not so:
  - the window control on Cashflows said it changes every table and that the cards count the whole book: it changes the chart alone, and the cards
    count the account chosen. The Ledger's now speaks of its table and downloads;
  - Policy Numbers named a table, agencies, that does not exist and was refused when typed; the names are now read from the policy itself. Its example
    changed nothing;
  - "Purchase floor outlook", "Floor looks ahead" and "Low-rated share" described something else, and the bend tie is not in points;
  - "Put back to check" on Coupons said the bond goes on the Watch List: it leaves it;
  - "Include matured bonds" said they were hidden after it was ticked; "Interest paid on" said interest is always counted by actual days.
- **All 43 policy numbers say what they do**; 24 had only POLICY.md's figure.
- **On a phone, the note of a left-hand card is whole**: it ran off the screen's edge and lost its first letters.
- Duration, average life, yield to cost, cost basis and the gains are explained without the words of the trade.
### Added
- A help text where one was missing: Day Count, Listing, Issue Date, Issuer, Deal Reference, Schedule source, equal instalments, Undo a Confirmation,
  the tax year and its file, and Units and Price on Edit Transaction.

## [4.13.3] — 2026-12-28
### Fixed
- **The log keeps to those who use the app.** Streamlit runs the app by itself every few minutes to see that it works, and
  each time read as a new visitor. The check is now said once, under the session `self`, and again only when its answer
  changes.

## [4.13.2] — 2026-12-28
### Fixed
- **Every refusal says what is wrong in plain words.** "Insufficient units. Available: 5, trying to sell: 10" reads "holds 5 bonds of this issue,
  so 10 cannot be sold"; "negative holdings", "par value", "metadata" and "price deviation" are gone.
- **The title says what did not happen**: a refused deletion or removal said "Not saved", and now says "Not deleted" or "Not removed". The line under it no
  longer repeats the title.
- **What was saved is said in full**: a corrected entry is named with its account, date and new amount, and a deleted one with its amount, in place
  of "Transaction updated!" and "Transaction deleted!".
- **If the database does not take a change**, the page says that nothing was changed and to try again; it showed the program's error alone.
- **Policy Numbers names the field on the form**: "“Family floor” (13) is above “Family cushion” (12)", where it said family_floor.
- **Import Statement**: when coupons were confirmed and a schedule was refused in the same press, the refusal was gone before it could be read. It stays.
- A page is named one way everywhere, "Records · Edit Security"; one of something is no longer "1 instalments" or "1 differ"; an empty page's box no
  longer repeats its heading, and headings have no full stop.
- The Ratings notice gives the day of the last good read in Indian time.

## [4.13.1] — 2026-12-28
### Fixed
- **No line is loose on any page.** A list with nothing in it (Tax, Watch List, Issuers, Issuer Health, Maturity, Coupons, Import
  Statement) says so in a box, as an empty page does, and an empty page's links stand in its box. What was just saved on Record Transaction and Add
  Security stands in one box with its links. SMEST's price for a chosen bond is in the box of its terms.
- **A refusal stands in the box it is about**: Policy Numbers, Payment terms, Pick, Fill from ISIN and Import Statement said it under the box.
- **Page links can be read in the Paper appearance**: "Add Security", "See it in Positions" and the others were pale grey on white, and in
  Streamlit's own font.
- A refusal no longer says "Not saved" twice, and a lookup, a file or a pick that failed says "Not filled", "Not read" or "Not picked".
- Terms Check no longer says twice that every bond agrees.

## [4.13.0] — 2026-12-28
### Added
- **Refresh offers**, on Pick and Candidates, beside the time SMEST was last read. It reads what is on sale now, with prices,
  yields, stock and ratings, also of a bond already held when it is on the list; about two minutes when the list is full. The same box says how many
  more or fewer there are than in the read before, and Candidates lists the ones that now pass, those lost and why, and the yields that moved.
- A pick made before a refresh is marked as made from an earlier list until Pick is pressed again.
- If SMEST does not answer, the last good list stays and the page says so. The next read can be made five minutes after the last.
  The ledger is not touched, and nothing is written to the data repository: after a restart the app shows the collector's list.
- **What a refresh finds is felt on every page it concerns**: a held bond's new rating, price or call date shows on Ratings,
  Market Value, Maturity and the policy pages at once, and a downgrade is a notice and an entry in What Changed, as when the
  collector sees one.
- Leaving the page while SMEST is read loses nothing: what changed is there on coming back.
### Fixed
- **A short list no longer takes the place of the day's.** SMEST listed 53 offers one morning and 155 that afternoon. An offer
  gone from the list is kept, marked: it is not on sale, and it still counts in the day's yields, by which the spread check
  and the level of the market are judged.
- **No line is loose on Pick, Candidates or Policy Monitor**: what a refresh changed is in the box of its button, and what else to
  know of a pick (how its coupon counts, money not placed, how to record it) is in the foot of its table.
- **A pick no longer leaves the page when the market's level moves the least returns.** It stays, marked as made before.
- Issuer Health dates its reports by when a report was read, not by the day of the offers.
- "Sources not refreshed" gives its time in IST (it was UTC), and does not call offers old that were read since.
- Coming back to Pick with an amount already given no longer shows a Streamlit warning over its box.

---

## [4.12.0] — 2026-12-28
### Added
- **The terminal says what was done with the app**, one line for each thing, always in the same columns: time, session, page,
  event, result, time taken, facts. Visits, pages, every save and refusal, the store, ratings, downloads and failures. A
  click that changes nothing adds no line, and nothing private is written: no bond, account or amount. The log had named
  bonds, and totals of the book.
### Fixed
- **A refresh no longer asks for the password again.** Without *Keep me signed in*, only this one connection was remembered:
  a refresh, a lost connection or an update signed you out. You now stay signed in until the browser is closed, or for half a
  day without use.
- **With *Keep me signed in*, Safari keeps it for the thirty days.** It drops after a week what a page's script wrote, so it
  is written again, to the same day, each time you come back. Signing out in one tab is not undone by another.
- **An update applies whole, also with changes waiting to be saved.** New pages ran on old code until a restart. What waits
  to be saved is held through an update, so the stored ledger is not loaded over it.

---

## [4.11.2] — 2026-12-27
### Fixed
- **Streamlit's own Share, star, edit and GitHub buttons are gone from the top bar**, as in the rest of the family. Only the owner saw them,
  and their icons could hardly be seen on white.

---

## [4.11.1] — 2026-12-27
### Fixed
- **On the narrowest phones a coupon to confirm shows its account and issuer whole.** Both had been cut.
- A search for "(" or "+" finds what holds it. It failed, or found everything.
- **Wide tables**: a text column that starts past the edge of the frame runs on one line. Wrapped, it made every row tall for words nobody
  could see yet.
- **A date or a figure is not split at the end of a line.** "to 29 / Dec" and "₹2.72 / L" were. Now the whole of it moves down.
- A list in the cards of the start screen breaks after its dot. A line could begin with one.
- The upload box is as tall as its words, which had run out of it.

---

## [4.11.0] — 2026-12-27
### Changed
- **The page list, after Samhita's.** A page's row is as wide as the fields and buttons under it; it stood 8px in from both sides.
  The open page has a blue icon and a blue, heavier name on a soft ground, and no bar at its edge.
  The titles of the groups stand in line with the rest of the menu.

## [4.10.2] — 2026-12-27
### Fixed
- **No developer's warning on the page.** Paper or Slate, or a chart's window, tapped again could print Streamlit's yellow box about
  "a default value" over the page, once after each start. The chosen one stays chosen, as since 4.9.5.

## [4.10.1] — 2026-12-27
### Fixed
- **On a phone the menu button has a bar of its own.** It floated over the page with nothing behind it, and lay on whatever
  was scrolled under it. The same on a wider screen when the menu is folded away.

## [4.10.0] — 2026-12-27
### Changed
- **Coupons reads as the check is made**: issuer, ISIN, account, interest, after TDS, then the due date and the days waited.
  Both amounts are in view on a tablet before any swipe. Repayments due, and the confirmed and not-received lists, follow
  the same order. The phone's rows are as they were.
- **Every other table was held to its own job**, and its deciding column moved up: the total on Cashflows, the weight on
  Issuers, the reason on the Watch List, value beside cost and gain on Market Value, the notice dates on Options Ahead, the
  ISIN and yield on Candidates, the amount on the Ledger, Tax and Import, the whole book before each account on Maturity and
  the rating and sector tables, and the account before the family in a pick. The tax file (Excel) follows its tables.
- **Long text wraps on a computer too**, so the Watch List, the change log and the audit trail are seen whole.
### Charts
- Overview, Cashflows (up to six months) and Maturity write each bar's total over it.
- Maturity draws the principal alone. Its cost, almost the same height, had a second bar beside each; it is in the figures
  a bar shows, with the share of the principal.

## [4.9.5] — 2026-12-27
### Fixed
- **A finger passing over a chart scrolls the page.** It drew a zoom box instead, and the page stood still. A tap still shows
  a bar's figures. To zoom or move a chart, choose Zoom or Pan in its toolbar first, on a computer too.
- **Cashflows names its months where they can be read.** Under All, 73 names were drawn over one another, and six ran
  together on a phone. A window over a year now names every third month or each January.
- **An iPhone or iPad no longer zooms the page when a field is touched.** Safari does so for type under 16px, so under a
  finger every field is 16px, the sign-in's too. A computer keeps 14px.
- **The menu's close button works at the first tap on a tablet.** It was hidden until the menu was touched. The button that opens
  the menu is a full finger wide, and on a small tablet held upright the menu closes once a page is chosen.
- Paper or Slate, or a chart's window, tapped again stays chosen. None was marked.
- On Issuers a phone shows the whole name with a bar's figures. Its start was cut.
- On a tablet a message's title stands over its words, not beside them; the name at the top of the menu is clear of the edge; and
  Import and Add Security show their hints whole.

## [4.9.4] — 2026-12-27
### Fixed
- **Turning an iPad in Chrome.** The page could keep the width and height of the way it was held, with the rest of the
  screen blank, also when its tab was in the background at the turn. It now takes the window's own size in one step.
- An address ending in `?turncheck` shows a small box with the sizes the device reports, for checking this on a real one.

## [4.9.3] — 2026-12-27
### Fixed
- **On a tablet every table keeps its issuer in view when it is swiped sideways**, wherever the column stands, or else the
  row's name. The Ledger and Cashflows had kept only the date, and Options Ahead, Realized Gains, Candidates, the policy
  numbers and the change log let the name go.
- **Long text wraps on a tablet.** Reasons, checks and audit details had run on one line, for up to eight screens. A short
  table grows with its rows. A phone and a desk are as they were.
- A faded row above today no longer shows its other cells through the one that stays in view.

## [4.9.2] — 2026-12-27
### Fixed
- **The tick tables scroll left and right on a tablet**, on Coupons and Record Transaction, as the other tables do. Their
  columns had shrunk until the amounts were cut, with nothing to swipe to. The box and the issuer stay in view, so what
  is ticked is always named. A phone held upright keeps its three-line rows.

## [4.9.1] — 2026-12-27
### Fixed
- **One slow site can no longer cost the whole ratings run.** GoldenPi took 16 of a run's 20 minutes; at 30 the job is
  stopped and every source's news is lost. A source now has 8 minutes and the run 24. One that is cut short is marked
  failed with what it read kept, and GoldenPi, the least needed, is read last.
- **A damaged download never takes the place of a good file.** The ledger's gave a bare error page, and now the usual
  "Not loaded" with Try again. The ratings file's was put in use without a word, and now the last good one stays and
  the page says so.
- **The positions file has the interest each position was paid.** The column read 0 on every row.
- Edit Transaction lists one day's entries with the last recorded on top. They came in no set order.
- The calendar file keeps its lines within 75 bytes, as the format asks.
- The notice about a repayment that does not fit named Edit Transaction under Operations. It is under Records.

## [4.9.0] — 2026-12-27
### Changed
- **Signing in is a screen of its own: the name, the password, and nothing else**, as in Samhita. The form stood in the
  sidebar of a landing page about the app. A phone keeps the sidebar closed, so nothing there said how to get in.
- The password, *Keep me signed in* for 30 days and the wait after wrong tries are as they were, and a link to one page
  still opens that page after signing in. Paper or Slate is chosen in the sidebar once in.
- The landing page is for an empty ledger only, after signing in.

## [4.8.3] — 2026-12-27
### Fixed
- **Section titles are drawn at the weight they were made for.** They asked for 650, which was not loaded, and came out as 700.
- **₹, ▲ ▼, ≈, → and the name in Devanagari look the same on every device**, on the page and in tables. Neither face's usual files have them, so each device drew its own.
- **The family skill** checks both: every weight is loaded, and every sign has a face.

## [4.8.2] — 2026-12-27
### Fixed
- An error or a warning has no coloured edge, like the other messages. Four kinds had kept theirs.
- **Charts group figures as the page does.** A scale or a hover reads 1,30,000, not 130,000.
- A chosen item in a list shows its whole name where there is room, and a message stands level in its box.
- **The family skill** has what Samhita's pass taught.

## [4.8.1] — 2026-12-27
### Changed
- Issuers writes each share past its bar and past the danger line, and a two-line name has room.
- Maturity has one figure over each bucket. On a phone, a figure on every bar was shrunk to 5px.
- **The policy numbers stand level, row by row.** Where a label took two lines the boxes drifted apart, and a phone read them a column at a time.
- Watch List, Ratings and Candidates put the reason beside the issuer, before the ISIN.
- Dates in tables on Maturity and Candidates read 24 Dec 2026, and days have their thousands comma.
- **The family skill** has what this pass taught.

### Fixed
- The file box has a name for screen readers.
- **A figure is never cut in two.** On a 1280px laptop a long rupee amount dropped its last digit to a second line, and on
  a phone its sign stood alone above it. The row now takes the size at which its longest figure fits.
- A line never starts with a dot, and a plus or minus stays with its rupees.
- Greek letters keep their case in headings: σ had become Σ, which means a sum.
- A table one or two rows longer than its panel is shown whole, and an empty cell reads "—".

## [4.8.0] — 2026-12-27
### Changed
- **Easier to read, in both appearances.** Text stands at 7:1 or more against what it sits on (it was 4.5:1).
  Nothing is set under 12px: labels are 12, figures and tables 14, explanations 16. Pages are a little longer
  for it.
- **Cards you can see the edge of.** They stand clearly off the page in Slate and in Paper.
- **Four colours that mean something:** green up, red down, amber caution, blue for the app itself. A
  direction is never colour alone: the figure carries its sign or arrow as well.
- **The header is in order at every width.** What it is, its value and its status stand in one band, the facts
  in a row of cells under it. On a wide desk all of it is one line. The parts used to drop wherever the room
  ran out.
- **A chart's head is in order too.** Its words stand at the left and its status in the right corner, and a
  line of phrases breaks at a dot.
- **One ring on a list you are using.** A small blue pill stood beside the chosen values: the focus ring of
  the hidden typing field.
- **The family skill** has these rules, and a check for each fault found by eye.

### Fixed
- On a phone, figures stand two to a row, the first across both when the number is odd.
- A table longer than its panel ends half-way down a row, so it is plain there is more.
- **The tape can be paused** with its own button. It stopped only under a mouse, so a tablet could never stop
  it.
- Chart text that was set at 9 to 11px is 12.

## [4.7.3] — 2026-12-26

A second pass over the collector and its readers.

### Fixed
- **CRISIL's rating actions are read in full.** The feed takes the end of the window where the reader gave its size, so only
  the newest hundred actions, less than one day's, had ever been read.
- **A rating feed that stops short of the days asked for is a failed source**, not a good read with nothing in it.
- A rationale of a securitisation trust, listed under the lender's name, does not count for the lender; neither does the
  withdrawal of one guaranteed issue.
- A credit enhancement "(CE)" in an agency's own document is kept with the rating, so the policy still looks through it.
- An ISIN whose row says "Withdrawn" is not given the next row's rating.
- ICRA: the weakest of an issuer's debenture lines is taken, not the first.
- **A put or call stays in the notices from its first notice date until it falls due.** Between two notice dates it had
  dropped out, just while notice could be given.
- Terms Check names a call date the ledger uses as the maturity, and says the money comes later if it is not called.
- Limits: issuers with equal shares keep one order.

### Changed
- A rating from ACER alone counts one notch lower for limits and expected loss, as one from Acuité or Infomerics does.

### Added
- **The agencies' own ratings are read for the bonds on offer too**, so Pick does not rest on the platform's copy alone.
- **Watch List: an agency's newer and weaker rating of the issuer**, also when that agency does not rate the bond held.

## [4.7.2] — 2026-12-26

The parts the second audit had not covered: the collector, its source readers, the Securities pages and the two bond forms.

### Fixed
- **A rating withdrawn on a bank loan no longer removes the agency from the issuer's bonds.** An Infomerics release rates
  the loans first and the debentures in their own table; the reader took the first line for the whole issuer, so a bond
  could carry a better rating than its lowest agency gives.
- **"Has not made timely payments" no longer passes the payment-record check.** Any text with the word timely had.
- **A short-term rating (A1+, A4) is not read as A.**
- **A price shown for a bond that is out of stock comes last on Market Value and says so.** The platform keeps its last
  price on the page, and it had passed for today's.
- The defaulted notice follows NSDL's record as it stands; NSDL's flag counts on any of a bond's rows.
- Renaming an issuer keeps its rating actions, so a withdrawn rating does not come back.
- After an outage the rating feeds are read back to the last good read, not ten days.
- The collector files prices and offers under India's date.
- Add Security saves the bond, its terms and its schedule together or not at all; so does Edit Security's payment terms.
- An issuer group typed in another case joins the group it matches.

### Added
- **A notice when one source has not been read for 36 hours**, though the run itself was fine.

## [4.7.1] — 2026-12-26

A second audit: the book replayed on other dates, the forms driven at random, the statement import, and the market feed.

### Fixed
- **A candidate's yield is checked against its price, call or none.** The platform's figure stood when a bond had no call;
  one above par was quoted at its coupon, compounded, 0.09 points more than it earns. The lower figure is now used.
- **The yield to a date is worked out on the bond's own interest dates.** Counting in average months missed an instalment
  or an interest day that is not the maturity's by up to 0.15 points. A yield to a call
  keeps the bond's interest day too.
- **An account that has sold its only bond still sees the coupon coming to it.** 4.7.0 left that case out.

### Added
- **A notice when a recorded repayment no longer fits the bonds held that day**, after a purchase is back-dated or its units
  corrected. The amount is the bank's, so it is named, not changed.

## [4.7.0] — 2026-12-26

An audit of every figure, against a calculator written apart from the app and sharing no code with it.

### Fixed
- **Past interest is worked out on what the bond's face was, whichever account recorded its repayments.** An account that
  had sold before a bond was repaid lost its past interest from the Cashflows, Coupons and Tax pages.
- **An instalment earns interest until the day it is paid.** One paid a day or more before the interest date took away
  that whole period's interest on the principal repaid: in the history, the projection, the yield and the duration.
- **A bond repaid in full before its date pays its last interest with the principal.** It had been left out.
- **The contract note says whose coupon it is.** Bought within 15 days of a coupon with accrued interest charged, the
  coupon is the buyer's; the app had always given it to the seller. Without a note the 15-day rule holds.
- **Bonds bought ex-interest accrue nothing until that coupon has gone.** They had shown interest that is the seller's.
- **A first coupon of 14 days is paid on its own.** It had been added to the next one. Shorter ones still are.
- **Bonds sold in full within 15 days of a coupon still show that coupon coming.** It is the seller's.
- **The day is India's.** The host's clock is UTC, so from midnight to 5:30 in the morning the app was a day behind.
- **The Tax Report opens for a year with principal back and no coupon.** It could not be drawn.
- **₹99,99,500 and above reads ₹1.00 Cr.** It had read ₹100.00 L.

### Changed
- **Tax gains sell the bonds bought first, first.** Each purchase keeps its own cost and holding period, as the return asks
  for demat holdings; it had used the average cost and an average date. Twelve months is counted by the calendar, not as
  365 days. Positions still shows gains on average cost.
- **The Candidates note says which yield is shown**: the lowest of the quote, the yield to maturity and to each call.

## [4.6.2] — 2026-12-26

### Fixed
- **Pick shows the coupon the bonds pay.** With a bond at 99 or less it had shown the purchase floor's figure, which
  counts that bond's yield as its coupon, and so read too high. That figure is now named apart. No pick changes.
- **Bends are in points or years.** The table had shown the search's own score as points: a maturity bucket 1.29 points
  worse read 0.07.

## [4.6.1] — 2026-12-26

### Changed
- **Pick asks for the amounts and nothing else.** The boxes for cash waiting are gone. What the issuer, group and BBB-
  limits count beside the bonds now comes from the ledger: principal and sale money back in the last 180 days, less the
  buys recorded after it.

### Fixed
- **A pick for two or more accounts is still there on coming back to the page.** Only the first account's amount had been
  put back, so the pick was not shown.

## [4.6.0] — 2026-12-26

The owner's decision, after the policy was run through simulated futures: money sat idle under the old numbers.

### Changed
- **A maturity bucket may fill to 45%** of the family before new money is kept out of it (was 35%). The 45% cap stays.
- **The least returns follow the market down.** When BBB+ and BBB offers yield less than the level the returns were set
  in (11.5% and 12.0%), averaged over 90 days, every least return falls by as much, up to 1 point. They never rise above
  what is set, and nothing moves until ten days of offers are in. Policy Monitor says where the market stands.
- **Issuer, group and BBB- limits are measured on the bonds and the cash waiting together.** Pick has a box for each
  account's cash. It is kept, buys recorded since come off it, and it counts for 30 days. With none entered, nothing
  changes. The purchase floor, credit anchor and maturity ladder are of the bonds alone, as before.

## [4.5.1] — 2026-12-26

### Fixed
- **Pick never buys more than was asked.** Half steps were rounded up: ₹1.5 lakh asked had been picked as ₹2 lakh. Whole
  steps within the amount are bought now, and the rest is said to be left over.

## [4.5.0] — 2026-12-26

Pick buys positions worth holding in the account they are bought in.

### Changed — Pick and the policy
- **No small positions.** What an account holds of a bond after a buy is ₹3 lakh or more. A small top-up is fine when it
  gets there. Offers with too little stock to make a position are passed over.
- **₹5 lakh is preferred** when it costs no more than 0.25 point of return. It had only broken ties of 0.02.
- **The maturity ladder is the family's.** An account's own spread is shown and no longer stops a buy: an account whose
  money comes back in one stretch could buy only in scraps, or not at all.
- A pick shows what the account holds of each bond after it.
- **Money that is not placed** says so, and when the account's own interest and principal make it a position.
- With several accounts, the order kept weighs position size as one account's pick does.
- **A large pick takes seconds.** Sets over an issuer's limit are no longer tried one by one, so more offers are searched
  too: ₹30 lakh for an account with little room had run for minutes, holding every failed set in memory.

### Fixed
- A second account's pick on the same day was offered stock the first had just bought: SMEST's figure is a day's read. A
  buy in the ledger since that read now comes off it.

## [4.4.0] — 2026-12-25

The family's standards carried through Nivesa, with what an iPad showed.

### Changed — every page
- **Turning an iPad.** A row of figures that did not fit left the page blank beside it. It now divides evenly and fills
  its row at any width: five as three and two, never one alone. After a turn the page also asks Safari to measure it
  again, for when Safari keeps the zoom of the way it was held.
- **Message boxes have no coloured bar**: warnings and Streamlit's own alerts now too, not only notices.
- **A refresh keeps the view**: the appearance, the account and the chart window. The account is kept as a short code,
  never as a name.
- **Tables sort** by a press on a heading, on the unrounded figure; a second press turns the order round and a third
  gives the table's own back. The first column stays in view when a table scrolls sideways.
- The chosen value in a select box stood 4px above the middle.
- The palest text and the main button in Slate were below the 4.5:1 that small text needs.

### Fixed
- ₹0.00 was drawn in the colour of a gain on Coupons.
- Coupons to confirm on an iPad held upright: "111 days ago" and long issuers were cut.

## [4.3.0] — 2026-12-25

Every page held to the look of the app's own tables, as Coupons was in 4.2.1, with the states seen only after a choice.

### Changed — every page
- A form is a panel like the rest: a strip that says what it is for, its fields, and a foot with the button. A refusal
  shows above the foot, beside the fields.
- A table's note and its downloads stand on the table's own foot. They had been loose on the page below it.
- A table's column headings have their full row. Their top 8px had been under the strip above.

### Changed — page by page
- **Record Transaction**: type, account, date, units, price and amount are one panel (they were three boxes and two loose
  fields). For a repayment, the bonds held and the amount per bond stand beside the amount. Repayments waiting to be
  recorded have a section of their own.
- **Edit Security**: the fields of a row line up again when the issuer has other bonds.
- **Import Statement**: the rows of the file and what to apply are two sections, with shorter choices.
- **Policy Monitor**: numbers go by their names, not their keys in the file, with POLICY.md's value beside each; the
  tables of limits are apart.
- **Pick**: when nothing can be placed, the reasons are a table, not one long sentence.
- **Tax Report**: the download is on the strip that chooses the year and the account.
- **Audit Trail**: settings and contract notes are named, not shown by key or id.

### Fixed
- **Cashflows**: each month's bar stood half a month left of its name.
- **Edit Security** on a phone: the holdings of a bond in two accounts ran off the side of the screen.

## [4.2.1] — 2026-12-25

### Changed
- **Coupons, To Confirm** and **Record Transaction, scheduled repayments** are now tables like every other one in the
  app: a panel with its context line, a heading row and aligned columns, the total and the buttons in the panel's foot.
  A row is ticked anywhere on it, and the box in the heading ticks them all. They had been loose lines on the page.
- Notices no longer have a coloured bar on their left; the title and a faint tint carry the severity.

## [4.2.0] — 2026-12-25

Every page read the way Coupons was in 4.1.0: what each control seems to say, what it does, and where the value ends up.

### Fixed — principal repayments
- One instalment credited to two accounts on different days lowered the face per bond twice. It now does so once, and
  deleting or moving either entry keeps it right.
- A repayment entered after a later sale was divided by the bonds left, not by those held on its date.
- The same repayment could be saved twice. The same day is refused; within 20 days it asks.
- A bank credit with interest in it was taken as principal. The expected principal is shown, and another amount asks.

### Changed — entering things
- A refusal or a check is said beside the button or field it is about, on every form, as well as at the top of the page.
- **Scheduled repayments not recorded**: a box for each, none ticked. One click had recorded them all.
- **Record Transaction** no longer picks the first account for you, and reads back what is about to be saved.
- **Add Security** no longer saves today as the maturity or 0% as the coupon when they were left alone, and spells an
  issuer as the book already does.
- **Edit Security**: a renamed issuer keeps its group, and the rename can cover its other bonds. The Credit Rating field
  says when it is not the one in use.
- **Import Statement** warns when the file fits another account, and asks per bond before replacing a schedule, which
  applies to every account holding it.

### Changed — reading things
- **Ratings** and the **Watch List** flag a rating fixed by hand that an agency has since changed. The override still wins.
- A coupon marked as not received is no longer in "Received to date" on Positions or in Cashflows' total. The **Tax
  Report** still counts it, and says how much that is.
- **Ledger** and **Securities** search takes an ISIN too; a bracket in the search stopped the Securities page. Securities
  filters by the rating in use.

### Fixed — policy numbers
- Changing one entry of a table (one rating's limit) dropped all the others.
- Numbers that cannot work, such as a lowest price above the highest, are refused. Back to POLICY.md asks first.
- **Pick**: the amount asked for is face value, and now says so.

## [4.1.0] — 2026-12-25

### Changed — Coupons: tick, then say what happened
- The boxes stay. Below them a bar that stays in view adds up what is ticked, before and after TDS, and asks what
  happened: **Confirm received** or **Did not come**. The Received On field under the list is gone: it looked like
  the date of the sign-off and was stamped on every ticked coupon as the day its money came.
- The sign-off is dated by itself and shown as **Confirmed on**. **Credited on** is the day the money came; it stays
  empty unless noted, and it can be noted only when one coupon is ticked, as can a different amount.
- Each line shows the coupon before and after 10% TDS, since the bank statement shows the second.
- **Not received** is a state of its own: at the top of the page, a red notice, and on the Watch List at once.
- Everything saved together can be removed together.
- Import Statement no longer ticks "Confirm coupons" by itself: the file lists what fell due, not what the bank got.

### Fixed
- The bank's figure typed as the amount received was taken as the interest before tax, so the Tax Report counted 10%
  too little. The interest before tax is now worked out, and the TDS asked for when the figure fits neither amount.
- A coupon could be recorded as received weeks before it was due.
- Correcting a bond's interest day lost the confirmations of its coupons. They now follow the coupon; one whose
  purchase is gone is listed instead of vanishing.

## [4.0.3] — 2026-12-25

### Changed — the order of sections on every other page
Each page was read top to bottom against one order: the answer, the figures, the overview, what is near, the detail;
what is in use before the form that changes it; a filter above exactly what it filters. Six pages changed.
- **Maturity**: The Ladder, Cash Coming Back, Options Ahead, then Bond by Bond, which had stood between them.
- **Issuers**: issuers, groups, then Security by Security; credit quality, which shows every account, stays last. A
  group past the 10% line is said once, in the answer, no longer in a notice above it as well.
- **Tax Report**: the tables follow the cards (interest, accrued paid, gains) and the download, which holds all of them,
  stands above them.
- **Policy Monitor**: the numbers in use come before the form that changes them. Which ones were changed is shown beside
  each name; it had been off the screen.
- **Edit Security**: what the sources hold first, then the terms, the payment terms and the issuer group, each with
  a heading.
- **Ratings**: the override form opens with no bond chosen.

## [4.0.2] — 2026-12-25

### Changed — the Coupons page, in the order the work is done
- To confirm: the late coupons first, then those inside the grace days, each group with its own "Tick all". A line
  leads with the amount and carries the ISIN, so two payments by one issuer on one day can be told apart.
- The cards follow the sections: fell due, late, awaited, confirmed.
- Before any coupon has fallen due, the page shows its answer and the tracking date, not four zeros and empty sections.
- "Confirmed" appears once there is one. The tracking date, a setting, stays last.

### Fixed
- With tracking set to start later, "the next coupon" named one from before that date, which would never be asked for.

## [4.0.1] — 2026-12-25

### Removed
- **Find a bond** and the page for each bond.
- The buttons under a pick. The note under it says where a bond is added and a buy recorded.
- The buttons beside the items under Today. Each item names the page where it is dealt with, where there is one.
- The line with a bell on every other page. Standing notices are under Today only; a default, a refused entry and
  a failed save still show everywhere.

## [4.0.0] — 2026-12-25

The working day in the app. Every page was timed and every regular job was walked in a browser on a copy of a
book, today and with the clock four weeks ahead; what follows is what those walks asked for.

### Added
- **Today**, on the Overview: what needs doing, each item with the button that opens the place to do it, and the
  money due in the next seven days.
- **A page for every bond** (Analytics · Bond): who holds it, its terms and rating, what to watch, money received
  and to come, every entry, its schedule, and what each source holds. **Find a bond**, at the top of the menu,
  opens it from anywhere by name or ISIN. A bond's page can be bookmarked.
- **Work carries forward.** Each bond of a pick has a button: a new one opens Add Security already filled from its
  ISIN, then Record Transaction with the bond, account and units filled in. The price is left for you to enter
  from the contract note. A bond's page opens its forms the same way.
- **Coupons are ticked from a list**, under their dates, and confirmed together. Nothing starts ticked.
- **Keep me signed in**, on the sign-in form and off unless ticked: 30 days on that device. The device holds an
  expiry date and its signature, never the password; signing out or a new password ends it.

### Changed
- **Pages open faster.** SQLite's empty side file had changed the cache key, so the whole book was worked out again
  on nearly every click. The projections and the policy's view are now kept between pages too.
- **A notice is read once.** Standing notices are in full under Today; other pages carry one line that leads there.
  A default, a refused entry and a failed save still show everywhere.
- **The account chosen on one page holds on the next.**
- A pick stays up while its bonds are being recorded, and says when its figures are from before a change.
- Record Transaction clears the units and the price after a save, as it does the other fields.
- On a phone the headline figures stand two to a row.

## [3.16.0] — 2026-12-25

### Changed — the way in
- **The app opens on its landing page.** The sign-in form is in the sidebar; the right password opens the ledger.
  Until then nothing of the ledger is loaded, and the page names no account and shows no figure. Signing out
  returns to it. A link to one page opens the landing page first and that page after sign-in.
- The sidebar starts closed on a phone, so the page is seen first there too.
- A wrong-password message in the sidebar is readable at its width.

## [3.15.7] — 2026-12-25

A whole-system audit: the ledger's maths, the store, the collector, the policy engine and every form.

### Fixed — entries that could go wrong
- **Payment terms belong to the bond on screen.** On Edit Security, choosing a second bond kept the first
  bond's instalments and interest day in the fields, and Save would have written them onto the second.
- **A new entry starts empty.** After a save, Record Transaction kept the last deal's accrued interest,
  reference, notes and ticked confirmations. Edit Transaction, Edit Security and the rating override now keep
  each entry's fields apart too; the override form shows the chosen bond's own override.
- **A price or a repayment of zero is refused** as a field left empty.
- **Saving survives a busy repository.** GitHub also refuses an upload when another file's commit lands at the
  same moment, or when an earlier upload got through but its answer was lost. Either had stopped saving until a
  reboot, which then dropped the unsaved entries. Only a ledger really changed elsewhere stops it now. A failing
  first save is no longer hidden behind the "First save" notice.
- **Add Security fills a part-repaid bond rightly.** SMEST shows the face still outstanding; the form wants the
  face at issue. It is now worked out from the schedule, and the form says so when the two do not fit.

### Fixed — figures
- **The interest day is checked.** Terms Check compares each bond's next interest date with SMEST's, so a bond
  whose interest day was never set is found instead of projecting coupons on the wrong day.
- Accrued interest in a short first period, paid with the next coupon, runs from the issue date.
- A bond maturing today stays on the maturity ladder for that day.
- Pick shows units on SMEST's outstanding face (a part-repaid bond had been reduced twice), and an old pick is
  cleared once the ledger changes.
- NSDL's "Semi-Annual" is no longer read as annual.

### Fixed — the policy, as written
- The BBB- and below limit is held 90 days ahead, as the other limits are.
- A callable bond is judged on its yield to worst: the lowest of the quote, its maturity and each call.
- Outlook and watch come from the agencies that count, the worst at the lowest grade; anything but stable or
  positive fails, and an outlook no source states is noted.
- A credit-enhanced (CE) rating counts for buying only through the issuer's own rating.
- A rating fixed by hand is used by the policy pages too.

### Fixed — the collector
- A source that could not read a single page is reported as failed, not as "nothing new".
- A bond sold or repaid in full is no longer counted as held.

### Security
- The delay after failed sign-ins counts every session, not only the current one.

## [3.15.6] — 2026-12-25

### Fixed
- **The forms offer the book's accounts on a hosted server.** 3.15.4 read the account list when the code was
  imported, and a hosted server downloads the ledger after that: the forms offered only the placeholder,
  "ACCOUNT 1". The list is now read again on every run, once the ledger is in place.
- **Edit Transaction always offers the entry's own account.** An account missing from the list had shown the
  first account instead, and saving would have moved the entry to it.

## [3.15.5] — 2026-12-25

### Fixed
- **Issuer bars hover with the issuer's name alone.** The concentration chart's hover took the name from the
  axis, which carries two spaces of padding, so it read "Elm Micro Credit  : 2.31% of cost". It reads
  "Elm Micro Credit: 2.31% of cost · ₹10,000.00" now.
- **Where the Book Sits hovers in full rupees.** One hover mixed the short and full forms ("₹3.00 L" beside
  "₹14,700.00"). Each figure is in full now, as on Maturity and Cashflows.
- **Counts agree with their nouns.** "1 rating moves", "1 agency actions" and "1 fail a check" read
  "1 rating move", "1 agency action" and "1 fails a check"; Pick's reasons read "1 of 1 set". What Changed
  also counts the issuer-report changes it lists, which its summary had left out.
- **The Policy form's two buttons sit together.** The form grid had evened the columns, so Back to POLICY.md
  stood at the middle of the form, away from Save. They sit side by side now.
- **Pick's Bends table opens on the target.** The bare order number led each row; the target's name is first
  now, as in every other table.
- **Options Ahead shows "—" where NSDL files no notice dates**, as every empty cell does, not a blank.
- **Fill stands as tall as the ISIN box.** On Add Security the Fill button was 34px against the 40px field
  beside it. A button in a filter strip now matches the fields' height.
- **What the Sources Hold reads both sources' options the same way.** NSDL's column showed its raw cell
  ("Put: 14/01/2027;NA; Call: NA"); it uses the 3.15.1 reading now ("put 14 Jan 2027"). SMEST's dates are
  labelled call or put as well.
- **Figures in years and days align as numbers.** A column with "2.26y" or "446d" in it had been read as text
  and set left; in Pick's Before and After table this put the percentages to the left. These columns are
  right-aligned now.

## [3.15.4] — 2026-12-25

### Changed
- **The accounts come from the data, not the code.** The forms offer the accounts named by
  `NIVESA_ACCOUNTS` (comma-separated) if it is set, else the `accounts` book setting (a JSON list, in the
  order the forms show them), then any other account the ledger already holds. A new book with neither
  offers one placeholder account. The public code no longer names the book's accounts.
- **Examples in the code, tests and this changelog are invented.** The few that named a real holding (an
  issuer, an ISIN, an account) now use made-up ones.

## [3.15.3] — 2026-12-25

### Fixed
- **Pick: a notched bond no longer sets its issuer's limit.** An issuer's limit follows its lowest rating
  from an agency that counts in full. A bond graded only by Acuité or Infomerics (counted one notch lower)
  sets it only when no other agency rates the issuer. An issuer rated A- in full, with one bond rated
  only by Infomerics, had been held to the BBB+ limit.
- **Pick: every set is tested.** The search budget is a million sets per account (it was 150,000), so an
  ordinary pick no longer cuts the offer list by expected-loss yield. The purchase-floor check runs first,
  and the family's issuer sums are no longer copied for each set.
- **Pick: a hair is not a bend.** A target missed by 0.02 or less is not counted as a bend, so it cannot
  outrank return.

### Changed
- **Pick: return ranks ahead of the maturity-ladder targets** (POLICY.md §6). The order is now: every rule
  (the ladder's 35% and 45% limits included), then the bends of the return and credit targets, then the
  highest expected-loss yield, then the health score, then the bucket and average-life targets, then entry
  size. Picks for several accounts are compared the same way.

## [3.15.2] — 2026-12-25

### Fixed
- **Call and put dates read from NSDL by field.** An NSDL put/call cell holds the option date first and its
  notice dates after it. Every date had been read as an option date, so a notice date showed in the rail as
  a put (a notice date three months before the put itself). Only the first field is the option now;
  the others are shown as notice dates (Maturity · Options Ahead, and the rail).
- **The rail says what the ledger assumes.** Each call or put notice compares the option date with the
  ledger's maturity. If they are the same date, the ledger already repays the bond then (a put needs
  exercising). If the maturity is later, the notice says to set the maturity to the option date and record
  the repayment if the option is used. A notice is also raised when an NSDL notice date is within 30 days.

## [3.15.1] — 2026-12-25

### Fixed
- **The read card's corner lines up at tablet width.** With the rail open on a tablet, the corner (the record
  chip, what to do, and why) wrapped under the signal to the left edge, right-aligned inside its own width:
  the chip sat centred over left-set prose. It now keeps to the right edge, as on a desktop. Desktop and phone
  are unchanged.
- **Aarambh joins the family.** The README's family table lists twelve applications, Aarambh among them: fair
  value for the NIFTY 50 PE, how unusual the gap is, and what that has been worth.

## [3.15.0] — 2026-12-24

A logic audit: a scratch book of four invented bonds (monthly, quarterly with an instalment schedule, annual
and matured unredeemed, semi-annual), nine trades across four accounts, every page driven, and each figure
checked against an independent calculation. Positions, realized P&L, accrued interest, money-weighted
yield to cost, coupon amounts (leap years included), face step-downs, the FY interest and gains and every
validation (oversell, buy before issue, repayment above face, edits and deletes that would leave a negative
holding) agreed. These did not:

### Fixed
- **A matured bond still earned a coupon.** A bond past its maturity with the repayment not yet recorded
  counted its full coupon in Annual coupon income and the weighted coupon. It now earns nothing; it stays
  in the book (and on the Watch List) until the repayment is recorded.
- **Tax: a purchase inside the record window.** Accrued interest paid on a buy settled within 15 days of
  the next coupon was computed as a positive accrual from the last coupon. Such a buy is ex-interest — the
  seller keeps that coupon, as the Cashflows and the interest rows already had it — so the buyer is paid
  the interest to the coupon date: the accrued is now negative, marked "computed, ex-interest".
- **Watch List: the most serious reason first.** A bond's reasons are ordered default, missed repayment,
  unconfirmed coupon, withdrawal, adverse outlook, failed issuer check, low rating; the answer sentence
  quotes the first, so a missed repayment is no longer hidden behind "rated BB+".
- **Import Statement: a short coupon was called a match.** A statement coupon within 0.5% of the projection
  read "matches the projection" (₹17.81 short on ₹5,917.81 passed). The tolerance is now a rupee.
- **Issuer Health: no report is not a failure.** An issuer SMEST has no report for was counted as failing a
  check. It now reads "No report", is not counted in "Fail a check", and the answer says how many cannot be
  checked.

### Changed
- **Cashflows** names principal already due with no repayment recorded, which the forward projection leaves
  out, so the totals are not read as everything the book is owed.
- **Pick** with nothing placed shows the amount asked ("₹5 lakh asked, nothing placed", not "₹0 lakh") and
  gives each reason as a share of the sets tried.
- **Maturity** shows "Due" for a bond at or past its date, not "0d" or a negative day count.
- **Issuers** quotes "the five largest together" only when the book has more than five issuers.

---

## [3.14.0] — 2026-12-24

A first-use audit: the app started on an empty data folder and used as a new user would — the first
screen, every page empty, adding the first bond from its ISIN, recording its purchase, then every page
with a one-bond book — and every table's columns put in one order.

### Changed
- **One column order in every table:** what the row is (issuer · ISIN, or the date for a table read by
  time), whose, what kind, size (units, face, cost, weight), return (coupon, yield, income), time
  (duration, maturity, days left), the evidence (price date, source), and long text last. One name per
  field across tables: Face, Cost, Yield to cost, Annual income, Days left; Acct for one account, Held in
  for several. Applied to Overview, Positions, Maturity (bond by bond and options ahead), Issuers (all three
  tables), Market Value, Watch List, Candidates, Issuer Health, Policy Monitor, Pick, Coupons, Import,
  Ledger and Securities.
- **Question titles** on the last reading pages: Ledger, Securities, Audit Trail, Tax Report, Pick.
- **Tax Report** puts its title and answer above the year and account choices.
- **Charts read in ₹ thousand** when the figures are under a lakh (a small book's axis read 0.005).
- **Cashflows:** the window's context names the window (DEC 2026 → MAY 2027), not the first and last
  month with a payment; one axis tick per month (a month was named twice); the whole window on the axis.
- **Empty states:** one message for an empty book and one for a missing intel.db, the same on every page,
  saying when the collector runs (twice a day, not "every morning"); "Pick" no longer says "Policy".
- Counts read "1 account", "1 issuer", "1 entry"; a ledger of one day reads "on 24 Dec 2026"; "Nothing comes
  back within a year" instead of "0.00% … (₹0.00)"; "Near-term Cashflows".
- A negative rupee amount reads −₹45.00 with the typographic minus, in tables and in prose.
- Candidates' "Book" column is "Held".

### Added
- **Start Here** on the first screen: Add Security, Record Transaction, Coupons, each a link with what to
  do there. "What It Shows" covers the Watch and Invest pages too.
- **Links instead of directions:** every empty state links to the page that fills it.
- **Add Security, after a save:** the form clears for the next bond and offers "Record the purchase of …",
  which opens Record Transaction with that bond chosen.
- **Record Transaction, after a save:** what was saved in words (type, units, issuer, account, date, price
  and amount), with links to Positions and the Ledger.
- **Coupons** with nothing due yet names the next coupon and its date.

### Fixed
- Add Security on a new install filled every term but the rating: the SMEST page it had just read carries
  the agencies' ratings, now used (lowest agency, newest per agency) until the collector has the bond.
- Removed the Issuers page's unused copy of the watch list (moved to Watch List in 3.12.0).

---

## [3.13.0] — 2026-12-24

UX audit: every table, chart, card and form checked against one set of rules, now written down in
docs/GUIDE.md ("How every page reads"), and applied.

### Changed
- **One way to write a date:** 24 Dec 2026 in tables, cards, sentences, panel contexts and notices,
  including dates carried through from a source (an agency's action date, NSDL's file date). Date pickers
  read day first.
- **One way to write a number:** percentages carry their % in the cell (Candidates, Pick, Policy Monitor,
  Market Value printed bare floats under "Yield %" headers); prices per 100 of face to two places; years
  as 2.10y; the typographic minus in prose too; short rupees on cards (Market Value, Watch List, Pick).
- **Watch, Invest and Market Value pages read like the analytics pages:** the page's question as its
  title, an answer in the book's figures under it, then sections with their own answers; panels carry
  SCOPE · count · order and no repeated title.
- **Ratings table** from 14 columns to 10: the rating in use and the agency it comes from, what was
  entered, every agency with its date, withdrawals and newer actions in one Notes column.
- **Pick:** the stale "largest first" note replaced (every order of accounts is tried); the before-and-
  after table formatted per row (% and years); bends in points; the left-out offers listed once, not per
  account; the floor colour follows the floor.
- **Policy numbers** are a labelled form by POLICY.md section, with POLICY.md's value in each field's
  help; only the tables (rating limits, haircuts, buckets, weights) stay JSON; "Back to POLICY.md".
- **Long text columns last** in Candidates and Issuer Health, so the figures stay in view.
- Overview's yield card is "Yield to Cost (WA)", as on Positions; Maturity's bucket column is "Bucket".
- Coupons says when tracking has not started yet, instead of "projects 0 coupons".
- Edit Transaction no longer shows the entry's internal id.

### Added
- **Add Security fills from SMEST first** (read now; the collector's copy when SMEST cannot be reached):
  also day count, listing, interest day, rating status and notes (security, guarantee, issue size). The
  issuer takes the ledger's spelling when already held. A note lists every field filled and its source;
  a warning names any field where NSDL's record disagrees (a maturity that is really a put date).
- Record Transaction's SMEST reference shows the price per bond as well as per 100.
- Help on every input that had none (filters, Pick amounts, Units, Price, override form).
- The collector keeps SMEST's day count, exchange, next interest date, guarantor and security name.

---

## [3.12.0] — 2026-12-24

System audit. The data layer reaches the operations pages; the rail follows the work.

### Changed
- **Navigation.** Analytics (now with Market Value) · Watch (Watch List, Ratings, Issuer Health, Terms
  Check) · Invest (Pick, Candidates, Policy Monitor) · Operations (Record Transaction, Add Security, Import
  Statement, Coupons) · Records (Ledger, Edit Transaction, Securities, Edit Security, Audit Trail).
- **Watch List** is its own page, first under Watch: what needs watching, then what changed, then whether
  each source answered. It replaces What Changed; Issuers points to it.
- **Terms Check** no longer lists put and call dates as differences (the ledger has no field for them);
  they are listed on Maturity.
- **Pick shortlist.** When the search budget trims the shortlist, the best three A- or better bonds are
  kept, so a set the anchor target needs is not cut away.

### Added
- **Watch reasons from the sources:** NSDL default flag, negative outlook or rating watch, an agency's
  withdrawal, a held issuer failing the policy's issuer checks, a call or put within 30 days.
- **Maturity · Options Ahead:** call and put dates filed with SMEST and NSDL for bonds held, within a year.
- **Rail notices** for a call or put within 30 days and for a collector that has not run for 36 hours.
- **Overview · Needs attention:** one line naming what to look at, and where.
- **Add Security · Fill from ISIN:** issuer, coupon, frequency, face, issue and maturity dates, repayment
  schedule and live rating from SMEST (the collector's copy, else read now; only the ISIN is sent).
- **Record Transaction:** the day's SMEST offer for the bond (price, yield, stock), for reference.
- **Edit Security · What the Sources Hold:** the bond's terms on SMEST and NSDL beside the ledger's.
- **Securities:** the rating in use (override, live with its agency, or as entered) beside the entered one.
- **Pick:** units per leg (whole-bond check) and whether the bond is in the ledger yet.

---

## [3.11.0] — 2026-12-24
### Added
- **The investment policy runs in the app.** `core/policy.py` is POLICY.md as code: returns and the purchase
  floor, the bond and issuer checks, issuer and group limits by rating (after the pick and 90 days ahead, a
  limit already broken grandfathered), top-ups and new positions, the maturity buckets, and §6's order of
  choice — every rule, then the fewest and mildest bends in the fixed order, then the health score, then the
  highest expected-loss yield, then entry size. Every number is a default from POLICY.md that can be changed
  on the Policy Monitor page.
- **Four pages under Policy.** *Pick*: an amount for one or more accounts gives the bonds and amounts, the
  family and the account before and after, the bends, a substitute for each bond, and every offer left out
  with why; several accounts are picked so they never take the same stock, each order tried. *Candidates*:
  today's monthly SMEST offers with every check passed or failed. *Policy Monitor*: the family and each
  account against every limit and target, and the purchase floor. *Issuer Health*: each held issuer's
  payment record, revenue and profit from its SMEST report, and its checks.
- **The collector reads the market.** A new source, *SMEST market*, keeps the day's offer list, reads the
  page of every monthly offer (rating, quote, stock, terms) and the report of every held or offered issuer
  (payment record, yearly revenue and profit, strengths and concerns). A held issuer whose payment record stops
  reading "timely" is posted to What Changed.

## [3.10.0] — 2026-12-24
### Added
- **Intelligence: the book watched from public sources, every day.** A collector (`intel/`, run as
  `python -m intel.run`) reads, for every live ISIN in the ledger, SMEST's bond page (every agency's rating with
  its date, the live quote and price history), NSDL's full debt list (terms, the defaulted flag, recorded
  ratings), GoldenPi's bond page (price, rating), CRISIL's rating-action feed, ICRA's company pages and
  Infomerics' press releases. It writes `intel.db` beside the ledger, never the ledger itself; a scheduled job in
  the data repository runs it each morning and again in the afternoon, and each daily feed is re-read ten days
  back so a late or back-dated filing is still caught. A source that fails or blocks is named and skipped.
- **The rating in use is the live one.** Per agency the newest rating date wins (an undated platform rating
  counts only when no dated one exists); a rating a platform no longer shows is dropped; an agency that has
  published the withdrawal of its rating drops out; the bond carries the lowest of its agencies. Every page
  reads that rating; the entered one is kept beside it, and a hand override (with its reason, audited) wins.
  With no `intel.db` the book is exactly as before.
- **Four pages under Intelligence.** *What Changed*: rating moves (downgrade, upgrade, watch), agency actions on
  held issuers and NSDL default flags, with each source's last good read. *Ratings*: each bond's live rating,
  agency, rating date, since when, every agency beside it, what was entered, and agency actions newer than the
  rating on file. *Terms Check*: the ledger against NSDL — coupon, maturity, interest frequency, put and call
  dates (a ledger maturity that is a put or call date is said so), the defaulted flag. *Market Value*: the
  positions at the newest platform price (per cent of face, clean; older than 45 days is "not priced", setting
  `price_max_age_days`), against cost, with the price's date and source.
- **The rail names a default and a fresh downgrade** on a held bond (a downgrade or negative watch for 14 days).

## [3.9.13] — 2026-12-24
### Fixed
- **The shared default hover names a bar lying down.** A horizontal bar with no hover of its own was given the
  shared default, which formats the y value: on a bar lying down that is its name, so the hover printed "—"
  where the holding belonged (Samhita's Risk & Return Contribution read "— · −0.10%", fixed there in its own
  chart). The default now reads the figure from x and names the bar, "GOLDIETF: −0.28", so a chart added later
  without a hover cannot fall into it. Upright bars and hand-written hovers are unchanged.

## [3.9.12] — 2026-12-24
### Fixed
- **A bar lying down hovers as itself.** A chart of horizontal bars took the shared x hover, which is headed
  by the x value: on a bar lying down that is its own length, so a hover read "7.237" over "Agriculture:
  7.2%". Such a chart now hovers one bar, named. A series named beside its hover reads "Read: −20", as every
  other line does, not Plotly's "Read : −20". Both rules sit in the shared chart helpers.

## [3.9.11] — 2026-12-23
### Fixed
- **A chart's hover reads as the family writes.** A date in a hover read as Plotly writes it, "Aug 11, 2026";
  it now reads "11 Aug 2026", "Mar 2026" for a monthly series, with the time for an intraday one, on every
  chart whose axis does not name its own format. A value that rounds to zero no longer carries a sign: "−0.00"
  and "+0.0%" read "0.00" and "0.0%", as in the family's tables. A value in the default hover keeps its
  thousands separator, "13,294.10" as on its axis, not "13294.10". The rules sit in the shared chart helpers,
  so every chart passes through them; they come from Vaaydo 7.5.1's Health chart.

## [3.9.10] — 2026-12-17
### Fixed
- **A coupon was projected on bonds bought ex-interest.** Bonds settled within 15 days of a coupon do not
  earn it; the coupon history always counted this way, but the projection paid every coupon on the whole
  position, so a purchase settled a few days before a coupon was shown receiving the seller's coupon. The
  projection now takes those bonds out of that one coupon (a sale inside the window keeps it), on
  Cashflows, Maturity, the tape and the Tax Report's interest still to come.

## [3.9.9] — 2026-12-17
### Added
- **Coupons: an Account choice**, as on Tax Report. One account narrows the summary, the figures and both
  tables to its own coupons, to check against its own bank statement, and "Confirm every late coupon" then
  confirms that account's alone. The choice lists every account with a coupon since tracking began; the
  tracking date stays one date for every account.

## [3.9.8] — 2026-12-16
### Fixed
- **A button keeps its words whole.** A button's label broke anywhere once its column was narrower than one of
  its words, so a squeezed row could read "REFRES / H", "POSITI / ONS" or "BANKNI / FTY". A label now breaks only between
  words; a column holding a button may still shrink, but never below that button's longest word, and when a
  word cannot fit, the row wraps instead of squeezing it. The rule sits in the family's shared block, measured
  under every app's theme at 320, 390, 834 and 1024px in Paper and Slate.

## [3.9.7] — 2026-12-16
### Fixed
- **A checkbox's box sits level with its option.** Streamlit sets the box 4px under the top of its label,
  which centres a 16px box on a 24px line; the family's options are 12px type on an 18px line, so the box hung
  3.5px below its text and below the option's (?) mark (Record Transaction's *Include matured bonds*, the
  schedule's *Fill equal instalments instead*). It now sits on the centre of the option's first line, 1px
  down, worked out from the option's type size, with the option's line height set to match; a toggle's track
  moves the same way, and an option that wraps keeps its box on the first line.

## [3.9.6] — 2026-12-15
### Fixed
- **Legends stay under the chart on a phone.** A legend was placed a fixed distance under the axis, in a 58px
  strip that holds one row. When it wrapped to two or three rows (a phone, and above all a phone turned to
  landscape) Plotly pulled it back inside the figure, over the lowest pane and its dates (the maturity
  ladder's account names), and after a turn it kept the room it had made at the old width. It now stands on
  the figure's bottom edge, and Plotly keeps room for every row it is drawn with, at every width and after
  every turn: one row sits where it did, just under the dates; more rows take their height from the plot.
- **No room kept for an x title that is not there.** Every chart without an x title was given an empty one,
  and Plotly keeps about 40px under the axis for any title but its own default, an empty one too. That room is
  gone: a chart ends under its dates as its margin says, and a legend sits just under them.

## [3.9.5] — 2026-12-15
### Fixed
- **One input set across the family.** Each app styled only the inputs it used, and any other input fell to
  Streamlit's static dark base: a near-black slab on Paper (a date picker in four apps, a multi-select in
  eight, a number's − and + in eight, a notes box in nine). The inputs an app did style disagreed between
  apps: white or grey fills (Vyāpti's As of was grey under a white Judge against), 34 to 40px tall, values at
  11, 12 or 16px. The shared block now carries one set for every app, used yet or not. A field is one bordered
  box, white on Paper and the recessed well on Slate, 40px tall, its value in the data face at 11px, the
  accent on focus; a number's − and + sit inside its box; a multi-select's values are quiet chips; the
  calendar is painted from tokens; a checkbox or toggle names its option in the reading face, with no square
  behind its (?). The set sits in a cascade layer, so no app's own field rule repaints a field, and Paper's
  white is a new `--well` token in LIGHT_TOKENS. In Nivesa the main pages' fields are 40px (they were 38px)
  and the rail's date box 40px (35px); a checkbox in a row of fields stays centred on them.

## [3.9.4] — 2026-12-15
### Fixed
- **The help mark at the label's scale.** Streamlit draws the (?) that a `help=` puts beside a control's label
  at 16px: a 13px ring beside the family's 9-10px uppercase labels, more than twice their capitals and the
  largest thing in a rail of quiet labels (Vyāpti's Judge against and As of showed it). It is drawn at 12px,
  the size of the family's own (?) on a metric card, centred on the label's line.

## [3.9.3] — 2026-12-14
### Fixed
- **An alert reads in the family's type.** Streamlit's alerts (an error, a warning, a note, a success) were
  given the family's type on their box, sans at the small size, but the message inside is Streamlit markdown,
  and its wrapper sets Streamlit's own 16px Source Sans between the box and the text, so every message read in
  Streamlit's type, off the scale. The message now takes the box's type.
- **An alert shows its kind.** The rules that colour an alert by kind keyed on a `kind` attribute Streamlit
  does not set (it marks the kind on an inner element), so none of them matched: every alert wore the same
  neutral edge and fill, and an error read like a success. They key on the inner mark now: an error takes the
  short colour, a warning the caution colour, a note the system colour, a success the long colour.

## [3.9.2] — 2026-12-14
### Added
- **Tax Report: an Account choice** beside the financial year. One account (one taxpayer) narrows the
  headline, the figures, every table and the Excel download (named for the account) to its own year; All
  is the family view as before. Every account with anything in the year is offered, including one that
  sold all its bonds during it.

## [3.9.1] — 2026-12-14
Family fidelity for the pages 3.8 and 3.9 added (Tax Report, Coupons, Import Statement).

### Fixed
- **A loss printed with a hyphen: "-₹258.00".** Rupees, the compact Cr/L form and percentages now carry the
  typographic minus (U+2212) ahead of the ₹, as every family number does, and a figure that rounds to zero
  carries no sign (a residue printed "-₹0.00"). The family's render layer turns a hyphen before a digit
  into a minus, not one before a ₹, so the Tax Report's lede, its Realized Gains figure and both its tables
  showed the hyphen. `fmt_inr`, `fmt_inr_short` and `fmt_pct` are listed as amended in the source-identity
  test.
- **A zero rupee figure in a sign-coloured column read "0.00".** The cell's zero test ran before the
  column's own formatter; it now tests the column's text, so a flat sale's gain is "₹0.00", in the quiet ink.
- **Import Statement's Check column read "differs by -43.15".** It carries the typographic minus.
- **The chosen file's size under Import Statement was all but invisible on Paper**: Streamlit's own 14px
  faded ink, 1.21:1 against the panel. It is the file name's mono at 10px, in the tertiary ink.
- **Coupons: "Save tracking date" and "Remove confirmation" sat above the field beside them.** The columns
  align to the bottom in place of an empty-line spacer.

---

## [3.9.0] — 2026-12-14
From a run of the app from scratch as its user. (The accrued-interest hint, the Overview's "Needs Your
Attention" and a one-table price entry were tried in this release and left out.)

### Fixed
- **A bond bought after an instalment no account held kept its full face.** The face steps down only when a
  repayment is recorded, and nobody could record one for an instalment paid while nobody here held the
  bond: a bond bought after it carried twice its face, twice the coupons and principal, and a 70% yield to
  cost. Such an instalment now steps the face down by itself (new `face_steps` table, audited): when the
  bond is added (instalments already due) and when it is bought (instalments that fell due while no
  account held it). If a purchase recorded later shows an account did hold the bond that day, its
  repayment takes the step over: the face goes down once, not twice.
  Deleting or moving that repayment, the purchase under a due instalment, or recording a back-dated
  sale, leaves an instalment no account held: it steps the face down by itself again (one an account still
  held goes back under Repayments due).
- **A matured bullet bond never showed under Repayments due.** A bond past maturity with face outstanding,
  still held and with nothing recorded, is now listed for its whole face.
- **Table panels with history cropped their last rows** (Maturity "Bond by bond" hid a row): the scroll
  area was taller than its frame.
- **Import confirmed coupons dated before coupon tracking starts.** They are shown as "Before coupon
  tracking" and not offered for confirming.
- **A coupon a few days unconfirmed put a bond on the watch list.** Only a coupon not confirmed 30 days
  after its date does, worded as not confirmed rather than late.

### Changed
- **Record Transaction:** units and price sit above the form, so the amount follows them as typed (it used
  to stay at ₹0.00). The same deal entered twice (same bond, account, date, type, units
  and price) is caught and needs ticking as a separate deal. One date: the transaction's Date is the
  settlement date, and the contract-note fields no longer ask for it again.
- **Edit Transaction:** a delete asks for a tick first.
- **Coupons:** tracking can be set to start on a date ahead (up to a year), so it can be set now for
  1 January.
- **Add Security** asks for the **face at issue**, takes off the instalments already due and says what the
  face is today; its schedule check works on that face. Day count, listing, face, frequency, bond type and
  sector start at the book's most common values (Actual/Actual when the book is empty), not 30/360,
  Unlisted and ₹1,000.
- **Edit Security:** the "N transactions exist" banner on every edit is gone; what it said is the face
  field's help.
- **One vocabulary:** equal instalments use the coupon frequencies' words (Semi-Annual, Annual);
  "Principal Repayment" without the underscore on Record and Edit Transaction and in the Ledger table; "Coupon + Principal" in the cashflow table for
  what said "Amortization"; table dates read 15 Dec 2026.
- Every page is in the sidebar; none is under "View more".
- **Market prices removed.** Edit Security's price fields (the form is now *Issuer group*), Positions'
  Market Value section and the watch-list rule for a low price are gone. An empty `market_prices` table
  is dropped when the book is opened; one holding prices is left in the file, unread.
- Stale text: the landing page no longer says coupons received are recorded; Issuers points to Edit
  Security → Issuer group.

## [3.8.2] — 2026-12-14
### Changed
- **The watch list is worked out from the book; nothing is flagged by hand.** A bond is on the Issuers
  watch list when its rating is BB+ or lower, when its rating status is adverse, when a scheduled repayment
  is more than 15 days past its date with nothing recorded, when a coupon is late under coupon tracking, or
  when its market price is below 90% of face. Each row says which.
- **Rating Status sits with the rating** in Add and Edit Security: stable, positive, negative, on watch
  (negative), issuer not cooperating, or withdrawn, as the agency states it. The "On rating watch" box and
  its free-text reason are gone from "Group and mark".
- A 3.8.0 watch flag becomes the rating status its reason names, once, at start; the old table goes, and
  its history stays in the Audit Trail.

---

## [3.8.1] — 2026-12-14
### Fixed
- **A purchase bought ex-interest keeps its contract note.** The note shows the accrued interest in brackets
  (negative: the seller pays the buyer back the interest to the coupon the buyer will not receive). 3.8.0
  refused a negative figure, in the form and in the table; the table is rebuilt once at start, keeping every
  row and its audit trail. Yield to cost keeps the computed accrual for such a buy (the same economics, with
  the coupon the engine already counts); the Tax Report shows the figure as recorded.

---

## [3.8.0] — 2026-12-13
A full audit of the system as its user uses it, resolved in five parts.

### Fixed — the numbers
- **Realized P&L and Principal Repaid count positions that have left the book.** A position sold in full, or
  repaid in full, dropped out of both totals with its history: realized gains and repaid principal on such
  positions were missing from the Positions KPIs.
- **A premium left on a bond repaid in full is a realized loss.** The cost the repayments did not cover was
  dropped instead of realized.
- **The Overview's "where the book sits" is the Maturity ladder**: by when the principal comes back, not by
  final maturity, so the two pages agree on an amortizing bond.
- **Positions shows the coupons received to date** (worked out from the units held), not ₹0.00.
- **Cashflows says schedules are stored**: the note still said the forward schedule was only inferred.

### Changed — the forms
- **ISINs are checked.** Spaces are dropped and letters upper-cased; a mistyped ISIN fails its check digit; a
  duplicate typed in lower case is caught. **A matured bond can be registered** for its history.
- **Edit Security refuses dates that contradict the ledger**: an issue date after a purchase, a maturity
  before an entry or before the schedule ends.
- **Interest is no longer offered as a transaction.** It is projected from the terms and confirmed under
  Coupons; booking it as well counted one income two ways.
- **Edit Transaction** names each entry's account and ISIN, and filters by account, type and security/ISIN.
- **Record Transaction** leaves out matured bonds with nothing outstanding (tick "Include matured bonds" to
  see them). **A security never traded can be removed** under Edit Security.
- **A buy keeps its contract note** (optional): accrued interest paid, settlement amount and date, deal
  reference and deal yield. The settlement must add up; the accrued paid replaces the computed accrual in
  the position's yield to cost.

### Added — risk, coupons, planning
- **Issuers: concentration by group, credit quality, sectors, watch list.** Issuers under one parent are put
  in a group under Edit Security → Group, watch and mark, and counted together against the 5% and 10% lines
  (a notice from 10%). Each account's cost by rating band and by sector. A watch list of bonds rated BB+ or
  lower and of bonds the user puts on watch, with the reason.
- **Coupons** (Operations): from a tracking date the user sets, each projected coupon waits for
  confirmation; one unconfirmed seven days after its date is late, on the page and in the notice rail.
- **Import Statement** (Operations): the platform's Cashflow View All export or a GoldenPi cashflow CSV, laid
  beside the book — coupons against the projection, repayments against the ledger, future repayments
  against the schedule — and applied (coupons confirmed, differing schedules replaced) only when asked.
- **Tax Report** (Analytics): a financial year per account — interest to date and still to come, TDS at 10%
  (estimated), accrued interest paid on purchases, realized gains by holding period — with an Excel export.
- **Market value** on Positions, from a clean price per bond entered under Edit Security.
- **Cash Coming Back** on Maturity: each account's cash over the next six months, and the principal to
  reinvest.
- **Calendar export** on Cashflows: the projected payments as an .ics file.
- The user's records beside the ledger (`core.extras`: contract notes, issuer groups, coupon confirmations,
  market prices, rating watch, settings) are audited like the ledger.

---

## [3.7.4] — 2026-12-11
### Fixed
- **A repayment recorded from Repayments due says what it is.** Every one was noted "Scheduled instalment",
  so a bond's maturity recorded for its other holders read as a schedule it never had. The note now names
  the instalment: "Redeemed at maturity", "Scheduled instalment", or "Part repayment, as recorded for the
  bond's other holders" (`core.schedule.due_note`; the due list carries where each amount came from).

---

## [3.7.3] — 2026-12-11
### Fixed
- **One holder's redemption no longer retires the others.** A bond's face value is one figure for every
  account. Recording one account's repayment at maturity took it to zero
  for all, so the other holders' positions left the book with nothing recorded and no
  warning — and the Maturity history would have listed them as redeemed for nothing. Now every recorded
  step-down makes the same per-bond amount due to each other account holding the bond that day: they are
  listed under Repayments due, with the one-step record, until recorded; and a position is shown as
  redeemed only once its own repayment is recorded. A scheduled instalment and its recorded step-down on
  the same date are one instalment.

---

## [3.7.2] — 2026-12-08
### Fixed
- **A figure that rounds to zero reads as zero.** A table coloured a signed cell by its unrounded value:
  +0.004 printed as 0.00 took the gain colour, and a column of zeros could read as a split between gains and
  losses (Pragyam's Style Attribution showed one). A cell that shows zero now takes no colour and no sign
  ("−0.00" is "0.00", "+0.0%" is "0.0%"), in the shared table and in every column it sign-colours.

---

## [3.7.1] — 2026-12-08
### Added
- **The ISIN in the Cashflows and Maturity tables.** Issuer and account do not name a bond — 15 issuers in
  the book hold two to four bonds each — so two rows of one issuer and one account on the same date could not
  be told apart. Both tables now carry the ISIN after the issuer, on the history rows above today too, as the
  Positions, Issuers, Ledger and Securities tables already do. Each projected cashflow carries its ISIN
  (`core.views.cashflow_projection`; the golden capture adds the same line to the 2.8.0 loop).

---

## [3.7.0] — 2026-12-08
### Added
- **History above today, in the tables themselves.** The Nearterm Cashflows table opens at a "Today" rule
  with the next twelve months below it, as before; scrolled up, the last twelve months of payments sit
  above the rule, dimmed. The Maturity table does the same with the positions that have left the book —
  every bond sold, or the whole face repaid — with when they left and the principal that came back. The
  table's visible height is the rows from today on, so the history is never in the way.
- **Past payments as the platforms paid them.** Principal is what the ledger records. Coupons are not
  recorded, so each is worked out on the bonds the account held on its date, at the face per bond of its
  period, for its actual days — and a purchase settled within 15 days of a coupon (after the record date)
  misses it, the seller is paid. Checked against the four platform statements: Jun–Nov 2026, Rs 9,65,714.52
  against Rs 9,65,714.53, no month off.
### Fixed
- **A short first stub is paid with the next coupon.** A first coupon falling fewer than 15 days after issue
  has no record date of its own; issuers pay it with the following coupon (Share India's 41-day and
  Unifinz's 39-day first coupons). Projections, yield and the history now do the same, and a buyer's accrued
  interest runs from issue across the merged stub.

---

## [3.6.5] — 2026-12-04 — *Every number signed with a minus*
### Fixed
- **Every signed number carries the typographic minus** (−0.97, not -0.97), as the family writes them. It
  is applied where numbers reach the screen rather than at each f-string that makes one: Streamlit's
  markdown (`ui.theme.typographic_minus`, installed once; HTML-aware: only text and title tooltips change,
  never a style or script, never a hyphen after a digit or letter, so dates and tickers keep theirs),
  the shared table's cell formatter, and the chart panel (hover values, bar and heatmap text, legend names,
  annotations; a hover field Plotly would print with a hyphen is formatted in Python instead).
- **The landing's claim is on the type scale on a phone:** 19px (`--fs-xl`), not 1.25rem (20px).

---

## [3.6.4] — 2026-12-01 — *A panel title keeps its words*
### Fixed
- **A panel title keeps its words.** A short title beside a long context shrank with it, so on a phone and an
  iPad the title broke mid-phrase (Sanket's *Sell · 3* read *Sell* above *· 3*; here and in Samhita, Swing and
  Arthagati too) while the context took the row. The title keeps its natural width; the context fills the rest of
  the row, or drops under the title when too little room is left. An empty right-hand slot no longer wraps onto a
  row of its own, which added 16px of empty band under the header. The shared fidelity block, in every member.

---

## [3.6.3] — 2026-11-30 — *A table's header on its panel*
### Fixed
- **A table's header sits on its panel's header band.** The table iframe began with 2px of top padding, a
  guard from before the panel header drew its own rule; it showed the panel's surface as a white strip
  between the grey header band and the grey column-header row of every table (plain on a phone: Vyāpti's
  Daily Breadth). The padding is gone; the band's rule is the one line between them.

---

## [3.6.2] — 2026-11-25 — *The Audit Trail's type on an iPhone*
### Fixed
- **Text keeps its size on an iPhone.** iOS Safari enlarges the text of a block it judges too wide to read
  ("text autosizing"): a table that scrolls sideways with long lines in it was drawn with its prose
  columns, and their headers, at twice the size of the rest (found on Nivesa's Audit Trail). The page and
  every table's own iframe now keep the type scale as written (the shared fidelity block, and the table iframe's stylesheet).

---

## [3.6.1] — 2026-11-25 — *3.1 to 3.6 in the family's form*
### Fixed
- **The Audit Trail reads in the ledger's words.** It printed column names and raw values ("redemption_schedule
  added", "credit_rating: Unrated → A", "principal_per_unit: 25000.0; notes: None"). Each change now reads as
  the forms name it: "Instalment added", "Payment terms added", "Credit rating: Unrated → A", "Due: 24 Dec 2031 ·
  Per bond: ₹25,000.00 · Source: IM p.14", "Interest paid on: 20th"; rupees Indian-grouped, dates as the book
  writes them, the coupon in percent, empty fields and internal ids left out.
- **The repayment schedule groups rupees the Indian way.** Its table heading and messages wrote "₹100,000.00"
  where every other figure in the book reads "₹1,00,000.00"; they now use the book's own formatter.
- **The Maturity ladder's legend matches its bars.** Plotly draws a bar series' swatch from its first bar, the
  amber Matured bucket, so "Face Value" was keyed amber over cyan bars. The legend now names each colour once:
  Principal (cyan, as the page's text calls it), Cost Basis (slate) and, when there is one, Matured (amber).
- **The equal-instalments checkbox (Add and Edit Security) is the family's.** On Paper its box was Streamlit's
  near-black square, its label an uppercase caption, and it sat on its row's caption line. The box is painted
  from tokens, the label reads in sentence case in the reading face, and it sits on the fields' line.
- **The sign-in form fits a password.** The show/hide button sat outside the field's border, "Press Enter to
  submit form" ran under it, and the field spanned the page. The field is one well with its button inside, the
  hint is not drawn, the form is a password's width, and the page ends on the family footer.
- **The rail's Refresh button is never half-hidden.** Twelve pages and the Session block stand about 925px
  (975px with Sign out), so on a 900px screen the family's pinned appearance switch covered the button's lower
  edge. Nivesa pins the switch from 1000px tall; below that it is the rail's last item.
### Docs
- The guide's rail and Ledger rows say what they are now (the Ledger is every transaction; the Audit Trail is
  every change).
### Checked
- The family fidelity scan over all twelve pages in Paper and Slate at 1440, 1024, 834 and 390px: no finding and
  no console error (it found 12 on 3.6.0, all on Paper: the checkbox's native border and the Audit Trail's raw
  values). Type on the family's tiers, in its two faces. The sign-in page, the payment-terms forms with a
  schedule, and the rail at 900px checked by eye in both widths. Tests: 260 passed, 5 skipped.

---

## [3.6.0] — 2026-11-25
### Fixed
- **Every save keeps the whole ledger consistent.** One check, `core.db.validate_ledger`, runs inside the
  transaction of every write — Record, Edit and Delete Transaction, and Record repayments — and rolls it
  back when it fails: no account's holding goes negative (the 2.8.0 rule and message), no principal
  repayment or interest receipt is booked to an account holding none of the bond on that date, and no
  face value falls below zero. Deleting or moving a purchase that repayments depend on, and an interest
  receipt for an account that never held the bond, were accepted before; they are now refused with the
  reason.
- **Edit Security saves in one transaction.** The bond's terms and its metadata were two separate writes:
  a failure in the second left the first saved. Both now commit together or not at all.
- **Face value follows the repayments.** Once a principal repayment has stepped a bond's face down, the
  Face Value field on Edit Security is locked (with how to change it): typing a new face left the
  repayments and the face disagreeing. A bond with no repayments recorded is edited as before.
- **One warning per matured position.** A matured bond whose redemption is listed under Repayments due
  (with its one-step record) is no longer listed again under Matured, not redeemed.
### Changed
- The Record, Edit Transaction and Edit Security save handlers are listed as amended in the source-identity
  test; the write-path tests still prove every 2.8.0 scenario ends in the same book with the same message.

---

## [3.5.0] — 2026-11-24
Audit of the bond maths against the four platform cashflow statements (about 2,000 actual and scheduled
payments over 56 positions): principal matched to the rupee before and after; interest was off by
Rs 23,078 (0.37%) and is now within Rs 1,658 of Rs 63.2 lakh (0.026%, issuer quirks); yield to cost agrees
with the statements' own cashflows to 0.7bp on average (median 0.0bp).
### Fixed
- **Interest by actual days.** Coupons were a flat rate ÷ frequency. They are now each period's actual
  days over the days in the year of payment (Actual/Actual, 366 in a leap year — the Indian NCD
  convention, verified to the paisa), or the bond's own day count (Actual/365 for issuers that use it).
- **The bond's interest day.** Coupons fell on the maturity date's day; many NCDs pay on the 1st, the
  20th, month-end…, with a last, shorter payment at maturity. A new per-bond setting (`bond_terms`),
  entered as **Payment terms** on Add and Edit Security, sets it; 18 bonds take it from their statements.
- **No interest before issue.** The first period started at the grid date before the issue date (three
  weeks of interest a bond never paid, on one position); it now starts at the issue date.
- **Coupons per lot held.** A position bought in lots earned coupons on all of them from a units-weighted
  average date; each coupon now counts the bonds held on its date and each purchase pays its own accrued
  interest (+26bp on a two-lot position against its statement, now 0bp).
- **Capital comes back when it is repaid.** The Maturity ladder put every bond's whole face at its final
  maturity; it now places principal by when it is repaid (instalments on their dates), and the headline
  is **average life** beside final maturity (book: 2.10y against 2.33y).
- **A bond repaid in full leaves the book.** Once its last instalment was recorded it stayed a live
  position with no face; it is now retired like a bond sold in full.
### Changed
- **Edit Security: Payment terms.** One form for the interest day and the repayment schedule; an empty
  schedule means the bond repays at maturity (no separate "remove" step).
- **Edit Transaction** shows the type without offering a change the save would reject, and a buy or sale
  takes at least one bond. **Record Transaction** shows the scheduled instalment near the chosen date
  when recording a principal repayment.
- The golden values are now the original 2.8.0 page code run on the current engine
  (`capture_golden.FIXES`); the maths is proved by `tests/test_bond_math.py` (statement rows reproduced
  to the paisa) and the reconciliation above.

---

## [3.4.0] — 2026-11-24
### Changed
- **A bond and its repayment schedule are added together.** Add Security takes the schedule (optional;
  empty for a bond that repays at maturity), with the same fields as Edit Security — instalment lines or
  N equal instalments — from one shared set of inputs. It is checked before the security is created, so
  a bond is never saved without the schedule it was entered with.
- **One check for both forms.** The schedule is checked against the bond's CURRENT face: the instalments
  still to come may not add up to more than it, and any rest is repaid at maturity. Instalments already
  behind the bond are reflected in its face, so a bond added part-way through its life takes its whole
  schedule without the check mistaking the paid instalments for an excess.

---

## [3.3.1] — 2026-11-24
### Fixed
- **Yield to cost on bonds that repay in instalments.** The projected coupon on a date that also carried a
  principal repayment was struck on the balance AFTER the repayment, dropping a month's interest on every
  instalment (from 2.8.0). Interest accrues on the balance outstanding over the period, so the repayment
  now reduces only the coupons after it. Varthana's yield to cost on projected coupons was 11.02% against
  11.60% on the interest it actually paid; it is now 11.54%. The golden values are re-captured from the
  2.8.0 code with this one line corrected (`capture_golden.FIXES`): only the sample amortizer moves
  (10.94% → 11.01% for an 11% bond bought at par).

---

## [3.3.0] — 2026-11-24
### Added
- **Redemption schedules.** Many of the book's NCDs repay principal in instalments; the ledger knew only
  the repayments already recorded, and projected the rest from their pattern — wrongly when one had been
  recorded (a bond with one ₹2,500 quarterly instalment on file was projected to repay ₹2,500 every
  month). A bond's contractual schedule (date, ₹ per bond) is now kept in `redemption_schedule`, entered
  on Edit Security as lines or as N equal instalments, checked against its face, issue date and maturity,
  and covered by the audit trail. When a bond has one, its projected principal, cashflows, yield to cost
  and duration follow it, and the remainder (if any) is redeemed at maturity.
- **Repayments due.** An instalment past its date with no repayment recorded for an account that held
  the bond then is listed in the notice rail and on Record Transaction, where one button records them
  for every such account (or for one security) in one transaction, through the face step-down and the
  chronology check.
### Changed
- The positions frame carries `principal_plan` and `has_schedule`; `get_positions_dataframe` and the
  cashflow projection are listed as amended in the source-identity test. Bonds without a schedule are
  computed exactly as before (the golden tests still match 2.8.0).

---

## [3.2.1] — 2026-11-24
### Removed
- **The ledger file leaves the repository, history included.** The private store now holds the ledger
  (its first copy checked row for row against this repository's), so `data/db/portfolio.db` is no longer
  tracked; the file, the old log files and the golden snapshots captured from the real ledger are
  removed from every commit on every branch. The 3.0.25 system is kept, without its data, on
  `archive/v3.0.25`.

---

## [3.2.0] — 2026-11-24
### Changed
- **The ledger moves to a private store.** The golden snapshot that carried the ledger's figures is
  replaced. `data/db/portfolio.db` stays tracked only until the store holds the ledger — the first start
  with `[storage]` set copies it there by itself when the store is empty — and is then removed with its
  history. A hosted Nivesa keeps its ledger in a private
  GitHub repository (`[storage]` in secrets): it loads the file once per server start, before the
  database opens, and commits it back after any run that changed it — so edits survive Streamlit Cloud's
  restarts, and the repository's history is a backup of every state. A load that fails opens nothing
  (an empty or stale copy is never saved over the ledger) and offers a retry; a save that fails is
  retried on the next action; a stored file changed outside the app is never overwritten, and the notice
  rail says so. An empty store waits for a first entry rather than saving an empty ledger. Without
  `[storage]` the local file is used as before; on Streamlit Cloud the rail warns that it will not last.
- **The suite runs on an invented sample book** (`tests/fixture_book.py`): accounts, a bond held across
  accounts, a pro-rata amortizer, interest receipts, a matured security. The golden snapshot is
  re-captured from the 2.8.0 code on it, so the golden, analytics and write-path tests run on every
  machine instead of skipping whenever the real ledger changed.
---

## [3.1.0] — 2026-11-24
### Fixed
- **Coupon dates on month-end maturities.** The coupon grid stepped back from maturity one period at a
  time, so a date that met a shorter month stayed short: a monthly bond maturing on the 31st paid on the
  30th of every 31-day month before the first November it crossed. Each date is now measured from maturity
  (k periods back), and amortization dates from their anchor, so the previous coupon date, accrued
  interest, the projected cashflows and the yield all land on the real dates. Four functions in
  `core/bonds.py` change and are listed as amended in the source-identity test.
### Added
- **Sign-in.** Set `NIVESA_PASSWORD` (environment) or `[auth] password` (Streamlit secrets) and the app
  shows only a password form until it is given; "Sign out" sits in the rail. Compared in constant time,
  with a growing wait after three wrong tries in a session. With no password set the app runs open, as
  before, and the notice rail says so on every page.
- **Audit trail.** Every insert, update and delete on `securities`, `transactions` and
  `security_metadata` is written to an append-only `audit_log` table by SQLite triggers (the row as it
  was and as it became, in JSON, with the UTC time), so no write path can skip it; the table refuses
  UPDATE and DELETE. A new **Operations → Audit Trail** page lists the newest 500 changes in words, with
  a CSV export of the whole trail.
- **Bond maths tests** (`tests/test_bond_math.py`): day counts, the coupon grid, schedules, yield to cost,
  XIRR, Macaulay and modified duration and accrued interest against textbook answers, independent of the
  book on disk (the golden tests skip whenever the book changes). Audit and sign-in tests in
  `tests/test_audit.py`.

---

## [3.0.25] — 2026-11-24
### Fixed
- **Help icons show on Paper.** A widget's (?) is a ring that Streamlit strokes with its own colour, near-white at
  60% from its static dark base, whatever colour the icon is given: on Paper the Account filter's hint, on
  Positions, Issuers, Cashflows and Maturity, all but vanished. The family's fidelity block now makes the stroke
  follow the colour, the quiet ink, brighter on hover.

---

## [3.0.24] — 2026-11-23
### Fixed
- **The chart window keeps its choice across pages.** The window control held the choice in its
  own widget state, which Streamlit deletes on any page that does not draw the control: a window
  picked on Cashflows came back as the default after a visit to Overview. The choice now lives in
  one session key that each panel's control starts from and writes back, and clicking the chosen
  window cannot clear it. Found in Vyāpti, whose shared component carried the same rule.

---

## [3.0.23] — 2026-11-20
### Fixed
- **A tooltip is one box, in the family's note type.** Every `help=` tip, the rail's refresh hint
  among them, drew a box inside a box: the tooltip rule styled the tip and the wrapper Streamlit
  nests in it alike, so it had two borders, two shadows and its padding twice. Its words kept
  Streamlit's own markdown type (Source Sans, 14px), so a two-sentence hint stood 250px tall in a
  narrow column. The wrapper is plain again and the words take the 10px mono note tier the rule
  always asked for: the same hint is one box, about half as tall, with every line inside it.

---

## [3.0.22] — 2026-11-20
### Changed
- **The footer names the family's author.** It read "Hemrek Capital", a name carried from 2.8.0; it
  now reads @thebullishvalue, as every other member's footer does, and so does the console banner's
  maintainer line. `COMPANY` leaves the source-identity check (it is branding, not logic) and gains a
  test of its own; the golden 2.8.0 source is unchanged.

---

## [3.0.21] — 2026-11-19
### Changed
- **The rail holds controls only.** The Book readout under the controls is gone (securities,
  transactions, accounts, last entry, database and version). Every member's rail reads identity,
  controls, appearance, and VAAYDO's never had one; where a readout stood, each app showed a
  different kind of fact, and each pushed the appearance switch further down. Nothing is lost: the
  book is on every page's command bar, its securities and transactions on their own pages, the
  version in the footer.
- **The appearance switch sits at the foot on every screen.** Streamlit ends the rail with 96px of
  padding, so the switch "pinned to the foot" floated well above it on every screen, and on a rail
  taller than the screen it sat below the fold. The rail now ends 16px under the switch (plus a
  phone's home-bar inset), and the switch is pinned: where the rail scrolls, it stays at the foot
  on the rail's own ground and the controls pass behind it. A rail that carries the page list pins
  it on a desktop at least 820px tall; on a smaller screen it is the rail's last item, 16px from
  its end, so a long page list never leaves it half-hidden over the controls.

## [3.0.20] — 2026-11-19
### Changed
- **The landing page reads as Arthagati's.** Below the masthead and the claim, three segments in
  one order: **Engines** (the three parts of the system, each a plain paragraph on what it does
  and why it matters, then three short facts), **Inputs & Scope** (what it can be pointed at and
  the history behind it) and **What It Shows** (the four things the book shows; a ledger has no
  run). This is the first-run page, shown while the book is empty; it had two segments (Coverage,
  What it tracks) and no word on the engines behind the book. Each section now opens with one
  sentence saying what it holds.
- **Plain words.** The copy says what each part does and why it matters, without the internal
  shorthand it carried (money-weighted, nominal at its coupon frequency, projected stream). A
  method's name stays only where it helps the reader.
- **One height, one row.** The three panels are one grid, so they stand at one height with their
  facts on one baseline; the four cards sit in one row, then two by two, then one per row on a
  phone (they were laid out by an auto-fit grid that could strand the last card on a row).

## [3.0.19] — 2026-11-18
### Changed
- **One console, shared by the family.** `core/logger_config.py` is now the family console, the same file
  in all nine apps, as the fidelity block of `theme.css` is for the page. Seven consoles had grown
  from one design (five copies of the same module, two more embedded in Samhita and Swing) and
  drifted: rules 60 and 70 wide, phases written three ways, timers rounded to whole seconds
  ("[0s]"), colour codes written into captured logs, a second run id printed under the first.
- **One grammar.** The product's banner once per process; a run's masthead (title, version, one
  run id, its start); its inputs in a labelled block; numbered phases with their time; numbered
  steps that close with what they produced and how long they took; labels in one column, long
  values wrapping under it at 72 columns; ✓ ⚠ ✗ ℹ in their colours; result cards; and a closing
  line, RUN COMPLETE or RUN FAILED, with the run's time and its warning and error counts.
- **Library output joins the run.** yfinance's HTTP errors (`HTTP Error 401: Unauthorized{"finance":
  …}`), its "possibly delisted" notices and Python warnings (a pandas RuntimeWarning with its full
  site-packages path) printed raw into the middle of a run. Each now arrives as one dimmed ⚠ line
  naming its source, once per run, counted as a warning.
- **Colour only on a terminal**, so a captured log is plain text (`NO_COLOR` / `FORCE_COLOR` honoured).
- **Nivesa wrote nothing to the terminal.** It now prints the family banner (product, version, the
  database it opened) and a Book run whenever the positions engine runs: the engine step and its
  time, and a card of the book (positions, issuers, accounts, face value, cost, coupon, accrued,
  yields, duration, maturity), in Nivesa's own rupee and percent formats. Ledger writes (a
  security added or updated, a transaction recorded) appear as they happen. The file log under
  `data/logs` is unchanged.

## [3.0.18] — 2026-11-18
### Fixed
- **Numbers written as text read as numbers.** A table column whose numbers arrive already
  formatted ("1,901.70", "+3.4%", "₹25,575", "12.4×", "1,625.48 (−14.5%)") was read by its type,
  text, so it sat left-aligned in the tertiary ink like a column of labels, beside the right-aligned
  numbers of the same table. A column whose every value is a written number (a dash for a missing
  one allowed) is now a numeric column: right-aligned, tabular, in the primary ink, and one the
  table colours by sign takes its colour from the written sign. The label column stays a label,
  whatever it holds. Brought from VAAYDO, where it was built.

## [3.0.17] — 2026-11-18
### Fixed
- **The appearance switch reaches the rail's foot.** The rail is meant to read identity →
  controls → settings, with the Slate / Paper switch pinned to its foot. It stayed under the last
  control instead in every app whose rail is shorter than the window: the rail's content column
  was only as tall as its content, so there was nothing to push against, and Streamlit 1.52 wraps
  a keyed container in a layout wrapper, so the pin sat on the inner block rather than on the
  column's item. The column now fills the rail and the wrapper takes the pin; a rail taller than
  the window scrolls as before. Found while bringing VAAYDO into the family.

## [3.0.16] — 2026-11-17
### Fixed
- **Chart tooltips print rounded numbers.** Plotly.js 3.1, which Streamlit bundles, rejects a
  number format that pairs the sign flag with a fixed precision (`%{y:+.2f}`) and prints the raw
  float in its place: a tooltip read "Consensus : 0.2295574715461816 · NEUTRAL". Plain formats
  (`.2f`) were never affected, so the leak sat only in the signed readings. Every chart now passes
  through `fix_hover_formats` on its way to the page, which formats each signed value in Python
  and hands Plotly the finished string; a unified tooltip's header (the axis value) is rounded the
  same way. Measured by sweeping the pointer across every chart on every page.

## [3.0.15] — 2026-11-16
### Fixed
- **The cursor and typed search text are visible on Paper.** Streamlit's base theme is the dark
  one, and its inputs carried that theme's near-white text colour into two places the theme never
  named: the blinking cursor in every text, number and date field, and the characters typed into
  a dropdown to filter it ("Select transaction", "Select security"). On Paper's white fields both
  measured 1.2:1, all but invisible. Both now take the page's ink: 17.7:1 on Paper, unchanged on
  Slate. A dropdown keeps its hidden cursor; the letters you type are their own feedback.

## [3.0.14] — 2026-11-14
### Fixed
- **A rail button's label is sized for the button.** Every button in the sidebar is a full-width
  44px action, but its label was 10px, the size of the 30px buttons in the page and the 24px
  theme toggle, so "RUN ANALYSIS" filled 79 of its 195px. The rail's buttons now carry the type
  scale's 12px. Where the rail narrows to 200px (1024px and below) the tracking closes from
  0.08em to 0.04em so the longest label still sits on one line. The theme toggle, the collapse
  arrow and the compact buttons in the page are unchanged.

## [3.0.13] — 2026-11-14
### Fixed
- **The sidebar stays open while you use a pop-up drawn from it on a phone.** Below 768px
  Streamlit collapses the sidebar on any press outside it, so a tap on the page dismisses the
  rail. A date picker's calendar is drawn in a pop-up layer outside the sidebar, so on a phone the
  first tap on a day or a month arrow counted as "outside" and the whole sidebar closed under the
  finger. Every pop-up now keeps its presses to itself, as dropdown menus always did, and only
  below 768px; a tap on the page beside the sidebar still dismisses it. The script that does this
  rides in a zero-height frame lifted out of the layout, so no block on any page moves.

## [3.0.12] — 2026-11-14
### Fixed
- **Every label in the system's own faces.** Measured in all eight apps: every button, segmented
  control, tab and expander title rendered its label in Streamlit's Source Sans at 14-16px (the
  control was styled, but Streamlit wraps the label in a container that sets its own font). Labels
  now inherit their control's face; the ticker's separators, slider values and multiselect tags
  take the system's mono; one widget micro-label everywhere; page names at the rail's 12px; titles
  break into balanced lines instead of leaving one word on the last line.
- **One vertical rhythm.** A section's rule sat 24-72px below the block above it depending on what
  that block was; KPI cards sat flush on the panel below them; stacked card rows touched. Now:
  blocks in a section 16px apart, a boundary (section rule, page footer) 40px below the block
  above, a header 24px above its first block, a caption 8px under the block it describes. No
  doubled rule under a tab bar.
- **Rows keep one line and one height.** Cards in a row share the row's height (a row read
  162/132/132/147/147px); a row of buttons no longer drops its last button onto a line of its own
  on a tablet, and its buttons match when one label wraps.
- Section titles in Title Case and descriptions in sentence case throughout.

## [3.0.11] — 2026-11-14
### Fixed
- **Nothing hidden under a panel's header band.** Streamlit slides the element after a markdown
  header 16px up beneath it; once the header took Pragyam's opaque band, that covered the top of
  charts drawn right under it (subplot titles, the labels of reference lines placed above the
  plot). A chart under a header now starts below the band, with its own 8px of air.
- **Column headings sit on the band's rule.** A table under a header row that also holds the
  window strip started 10px below the band; it now sits directly on the rule, as under every
  other header.
- **Values and names at the plot's edge are drawn whole** (they were cut by Plotly's plot-area
  clip), and **reference-line labels take their tone at full strength** (some reused their line's
  25% tint).

## [3.0.10] — 2026-11-14
### Changed
- **Pragyam's panel chrome, across the family.** Every chart, table and readout panel's header
  (its context line, meta and chip) sits on a tinted band above a rule, as Pragyam's always did,
  so a panel reads as a labelled object and its content starts below the band; seven apps drew
  the header on the panel's own ground, where it ran into the first table row or the top of the
  plot. A header that shares its row with a window strip tints the whole row.
- **Pragyam's table rhythm.** Tables take 30px rows (were 27px in most apps) with the cell padding
  derived from the row height, so every row is exactly the height its frame is sized for: no
  clipped last row, and no blank strip under it.

## [3.0.9] — 2026-11-14
### Fixed
- **One button face across the family.** Measured in all eight apps, in Paper and Slate, at rest
  and on hover, the primary (run) button had drifted into several faces: a grey rim on the accent
  fill and a light-grey hover with dark type (Paper's generic button rules outranked the primary's
  own), a dark label on the accent (a Paper rule inking every markdown paragraph reached the
  button's label — Sanket's Run Screener), and Streamlit's own sans at 8px corners (Pragyam). The
  generic rules no longer match the primary at all, and one face is stated once: accent fill and
  rim, white mono label, uppercase, 6px corners, each appearance's own darker accent on hover.
- **One segmented control.** The appearance switch's idle segments are unfilled with tertiary ink
  in every app (one filled them grey, one white, with three different label inks).

## [3.0.8] — 2026-11-14
### Fixed
- **A panel's opening copy keeps its gap below the header's rule.** The header is markdown, and
  Streamlit's -16px bottom margin pulled the copy up under the rule: its first line sat 2px below
  the line. When text follows a header, the header keeps its full height, so the copy starts 18px
  below the rule, as in Arthagati's one-block panels. Charts and tables, which carry their own
  top inset, are unchanged.
- A toast's icon takes the accent (it kept the native near-white on Paper).

## [3.0.7] — 2026-11-14
### Fixed
- **A fidelity pass over every page.** Every page, tab and expander was scanned at 1440, 1024, 834
  and 390px in Paper and Slate for clipped or overlapping text, content past its panel or the
  page, chart-label collisions, native-theme colours on Paper and unreadable contrast; each
  defect was fixed at the rule that caused it.
  - *Panel header rows wrap.* On a phone a header's control (the 3M…ALL window strip) was pushed
    wholly outside its panel, invisible and untappable; it now drops to its own line.
  - *Nothing in the rail is cut with an ellipsis.* Page names on the 200px tablet rail, the
    tagline, and a select's value wrap instead.
  - *The page no longer drags sideways.* A KPI card's hidden tooltip opened to the right of an
    icon in the card's top-right corner and widened the page by 171px; it opens over its card.
  - *No native near-white or near-black on Paper.* The open-rail chevron (the only way to the
    navigation on a phone or tablet), help marks, slider min/max labels, expander rows and
    borders, toasts and unstyled widget labels are painted from tokens.
  - *Fields share one height.* A text input's wrapper kept a transparent 1px border, so every
    text field was 2px taller than the select or number field beside it.
  - *The instrument chip* no longer clips the tops of its capitals.
  - *Forms line up row for row:* text, date, number and select fields are all 38px, so a two-column
    form no longer drifts (it reached 4px by the third row).
  - *Issuer concentration:* the 5% and 10% threshold labels lean apart instead of colliding on a phone.

## [3.0.6] — 2026-11-13
### Fixed
- **Nothing sits on a panel's edge.**
  - *Charts.* The chart box's 8px padding only displaced the figure, because Streamlit fixes that box
    at the figure's height: 8px out of its bottom (onto a footer's rule, or under the panel's
    clipping edge: the x labels, a bottom legend) and, on phones, 16px past the panel's right edge
    (the last x tick read "10(", the legend's end was cut). The top and bottom inset is now padding
    on the chart's container, and the figure fits inside it; the side inset is the figure's own
    margins (`PLOTLY_MARGIN` l/r +8; the issuer-concentration chart, which sets its own, the same).
  - *A panel's last line.* Streamlit gives every markdown block a -16px bottom margin, so a panel
    that clips at `overflow: hidden` ended 16px before its body did. Body markdown inside a panel
    keeps a zero margin, so a wrapped last line is no longer cut on a phone.
  - *Panel headers.* A long context line (instrument · window · units) wraps at word breaks instead
    of running off the panel on a phone.

## [3.0.5] — 2026-11-13

### Fixed
- **The chosen day reads as one disc.** The previous fix filled the day's inner box while BaseWeb
  still drew its own selection ring around it (a square inside a circle). The fill now goes on that
  ring (the cell's `::after`) and the inner box stays clear: one accent disc with a white number,
  in both appearances.

## [3.0.4] — 2026-11-13

### Fixed
- **The date picker's chosen day had no fill.** This BaseWeb build marks the chosen day with
  `aria-label="Selected. …"`, not `aria-selected`, so the calendar block's reinstatement never
  matched and its transparent reset wiped the fill. The chosen day is filled from the accent again,
  in both appearances.

## [3.0.3] — 2026-11-10

### Fixed
- **Black native surfaces on dark-mode phones.** With both `[theme.light]` and `[theme.dark]`
  in `.streamlit/config.toml`, Streamlit's native widgets followed the viewer's OS while the app
  follows its Paper/Slate toggle, so a dark-mode phone in Paper got near-black native surfaces.
  The config now has exactly one `[theme]` section (a fixed native layer for every viewer, as in
  Pragyam, Samhita and Swing), and the tab strip's overflow fade is painted from `var(--bg)`.
- The date picker is painted from the app's tokens in both appearances (Pragyam's calendar block),
  including the empty cells before the 1st and after the last day of the month.

## [3.0.2] — 2026-11-10 — *Tattva's tab icon*

### Changed
- The browser-tab icon is Tattva's exact mark — its cobalt ring-and-line in Tattva's own
  base64 encoding — so the three apps' tabs match. (Browsers that cached the old gold icon
  pick up the new one with the changed icon address.)

## [3.0.1] — 2026-11 — *iPad: the page fills the screen when the rail is collapsed*

### Fixed
- On iPad in portrait (and any window 1024px wide or less), collapsing the sidebar slid it
  off-screen but the page kept its 200px slot, leaving a blank strip. The narrow-rail width now
  applies only while the rail is open.

## [3.0.0] — 2026-11 — *The Graphite design system*

### Changed
- **The whole UI/UX is the Graphite design system of Tattva 2.8.0** (as ported to Nishkarsh),
  adapted to a bond ledger: Paper (light, default) and Slate (dark) appearances, Inter and
  JetBrains Mono, semantic colour, flat hairline panels, one component per job. The old
  dark-and-gold theme and every inline style are gone.
- **Navigation** is `st.navigation` pages in the rail: Overview · Analytics (Positions, Cashflows,
  Maturity, Issuers) · Operations (Record Transaction, Ledger, Securities, Add Security, Edit
  Security, Edit Transaction). The dashboard's six in-page tabs and the navigation dropdown are
  retired.
- **One page shell everywhere**: a tape of the next projected cashflows, the command bar (book,
  cost, weighted yield to cost, duration, positions, as-of, and a chip: CURRENT or n MATURED) and
  the notice rail, which now carries every form result and caveat (no pop-up success / error
  boxes).
- **Filters sit with what they filter**: each page's account filter is a strip directly above its
  panel; the Ledger's account / type / search filters likewise. The ledger page's "Record New
  Transaction" expander is removed — recording has its own page.
- **Code layout**: the single `app.py` is split into `core/` (the ledger's logic, moved unchanged)
  and `ui/` (design system and one module per page).

### Added
- Cashflows: a forward window (3M / 6M / 1Y / 2Y / ALL) on the monthly chart.
- Issuers: explicit concentration thresholds — caution at 5% of cost, danger at 10% (2.8.0's
  README described traffic lights the code never had).
- Securities: CSV export.
- Tests (none existed): a golden book of every number 2.8.0 displayed (date frozen), source
  identity of every moved function, and a write-path proof that every form operation leaves the
  database exactly as 2.8.0 did.

### Unchanged
- Every number: positions, yields, duration, P&L, accrued interest, cashflows, maturity buckets,
  allocation and concentration reproduce 2.8.0 exactly (golden test).
- The database schema, migrations, validation and every write path (write-path test).

### Dependencies
- `streamlit==1.52.2` pinned exactly, with `starlette>=0.46,<1.0`: the design system styles
  Streamlit's internal page structure, measured on this version.

## [2.8.0] — 2026-08

### Fixed
- **Yield compounding basis** — position YTC was returned as an effective annual rate while every other yield (coupon, `calc_yield_to_cost`) is nominal, compounded at the coupon frequency. The two were shown side by side and averaged together. On a monthly-pay book this overstated YTC by 50–92bps and made 32 of 36 premium-bought positions appear to yield *more* than their coupon, which is impossible. `_xirr` now takes the compounding frequency.
- **Phantom stub coupon** — the coupon grid is anchored at maturity, so the first projected coupon could fall a day after purchase and still pay a full period. Yields now solve against the dirty price (cost + accrued), the market-standard treatment. Worth up to 72bps on one position.
- **Duration ignored amortization** — `calc_macaulay_duration` always assumed a bullet, so a bond repaying principal was discounted as if the whole balance sat at maturity. One position measured 1.50y against a true 0.33y (+357%); another +40%. Duration, the today-anchored yield and the Cashflow tab now share one projected stream per position.
- **Interest receipts double-counted** — a recorded `Interest_Receipt` was booked as an inflow *and* re-projected as a future coupon, inflating YTC by +703bps on a 4y annual payer with two receipts on file. Projection now starts after the last recorded receipt.
- **Realized P&L on amortizing bonds** — principal repayments did not reduce the cost basis, so selling a half-amortized bond at fair value booked a phantom loss equal to the principal already returned. Repayments now reduce basis as received; capital returned beyond basis is a realized gain.
- **Matured bonds projected future cashflows** — `generate_amortizing_schedule` emitted the residual redemption at a past-dated maturity, adding phantom principal to "Principal Due" and to the cashflow chart. Matured positions now also get their own maturity-ladder bucket instead of showing as live 0-3M holdings.
- **Pro-rata redemption across accounts** — `face_value` steps down once per (bond, date) group, but the repayment cap checked later accounts against the already-reduced face. On a full redemption the second account could never record its share.
- **NPV solver** — both Newton solvers re-solved the rate mid-summation on the domain guard, mixing discount factors from two different rates into one NPV.

### Changed
- **"Nominal Yield" relabelled "Coupon"** — the column holds the coupon rate. Now that YTC is on a nominal basis too, the old label invited confusion between "nominal yield" (the coupon) and "nominal rate" (the compounding convention).

## [2.4.0] — 2026-07

### Fixed
- **Table Row Hover** — eliminated column shift by removing transform on hover for portfolio tables and markdown tables
- **Portfolio Composition Icon** — replaced grid icon with layers icon for better visual clarity
- **Vertical Rhythm** — standardized spacing between header, cards, and tabs using consistent design tokens

### Changed
- **Navigation Flow** — consolidated dual dropdowns (Analytics + Operations) into single unified Navigation dropdown for seamless user experience
- **Section Headers** — added descriptive subtitles to Capital Allocation, Concentration Risk, and Nearterm Cashflows sections
- **Section Headers** — renamed "Capital Allocation by Account" to "Capital Allocation" and "Upcoming Cashflows (Next 12 Months)" to "Nearterm Cashflows"

## [2.0.0] — 2025-07

### Added
- **Rebranded** from Nivesh to Nivesa (निवेसा)
- **Hemrek Capital Design System** — full Swing-family visual parity
- **Duration Engine** — Macaulay & modified duration per position and portfolio
- **Cashflow Intelligence** — projected monthly cashflows with stacked bar chart
- **Maturity Ladder** — 7-bucket maturity profiling (0-3M through 5Y+)
- **Concentration Risk** — issuer weight bars with traffic-light thresholds
- **Credit Quality Distribution** — bar chart by rating with color spectrum
- **Yield vs Duration Scatter** — bubble chart sized by position weight
- **Accrued Interest** — portfolio-wide estimated unreceived interest
- **Securities Master** — full read-only registry view
- **Extended Metadata** — bond type, credit rating, sector, listing, day count
- **Filterable Ledger** — filter by account, type, search by issuer
- **CSV Export** — positions and transaction ledger
- **Docker Support** — Dockerfile + docker-compose for containerized deployment
- **Backup Script** — automated database backup with retention policy
- **Collapsed Sidebar** — Swing-style navigation with gold-accented toggle
- **Auto-migration** — seamless upgrade from v1 database

### Changed
- Sidebar redesigned as radio navigation (from selectbox)
- All metric cards now have hover animations and gold glow
- Tables use consistent uppercase gold headers
- Buttons use gold outline with hover glow effect
- Navigation uses emoji prefixes for clarity

### Removed
- Market data / price update page (was already disabled)
- Old blue/navy color scheme

## [1.0.0] — 2025-01

### Initial Release
- Bond portfolio ledger with SQLite backend
- Buy/Sell/Interest/Principal transaction types
- Dashboard with 5 summary metrics
- YTC calculation using numpy-financial
- Account and issuer breakdown tables
- Edit security and transaction pages
