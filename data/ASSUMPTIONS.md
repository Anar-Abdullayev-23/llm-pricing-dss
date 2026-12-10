# Modelling Assumptions

Every assumption the system makes about the data, in one place. Each is implemented in code
and surfaced to the user rather than hidden. `PROJECT_PLAN.md` §5 carries the summary.

**Dataset:** Kaggle *Retail Price Optimization* — Brazilian e-commerce, derived from the
Olist public dataset. `data/raw/retail_price.csv`, 676 rows × 30 columns, 52 products,
9 categories, 20 monthly periods (2017-01-01 → 2018-08-01), no nulls.

---

## 1. Unit cost is a derived proxy, not a real cost

**The problem.** Cost-plus pricing requires a unit cost. The dataset has no cost column, and
no public dataset of SME costs with matching products exists.

**What the code does.** `pricing_dss/load_data.py::build_costs` computes, per product:

```
unit_cost = median(unit_price) × (1 − assumed_margin[category])
```

The median is taken across all periods for that product. `assumed_margin` comes from
`pricing_dss/config.py::CATEGORY_MARGINS`.

**Why this shape.** Working backwards from observed selling price through an assumed gross
margin is the standard way to estimate cost when only revenue is observable.

**Why freight is excluded.** An earlier version added `median(freight_price)` on top, on the
grounds that freight is real observed data rather than an assumption. Testing showed this
was wrong on both counts:

- It made **12 of 52 products (23%) appear loss-making** — derived cost above their own
  median selling price — because freight averages 25% of price here and reaches 56%.
- `total_price` equals `qty × unit_price` **exactly**, so freight is billed to the customer
  as a separate line rather than absorbed by the seller. It is not a cost of goods at all.

Freight is still recorded per product in `costs.freight_component` for reference, but it
does not enter `unit_cost`. The regression is locked down by
`test_cost_is_below_median_selling_price`.

**⚠️ The resulting weakness, stated plainly.** Because cost is now a fixed fraction of
price, `unit_cost / median_price` equals `1 − margin` for *every* product, and with a flat
0.35 margin that fraction is 0.65 across the board. The proxy therefore carries **no
independent information about cost** — it is a rescaling of observed price. Cost-plus
pricing on it is partly circular: at a 35% markup it returns roughly the median observed
price back.

This is unavoidable without real cost data: any cost derived from this dataset must be a
function of price. It is the reason the **cost override** below is the substantive
mitigation rather than a convenience feature.

**⚠️ Current limitation.** `CATEGORY_MARGINS` presently holds **0.35 for all nine
categories**. It is a placeholder. Because every value is identical, the per-category
structure currently carries no information — it is scaffolding for sourced figures, not a
claim. Replacing these with cited, category-specific retail gross margins is an open task
in `PROJECT_PLAN.md` §7.

**How the limitation is contained.**

1. Every row in `costs` carries `cost_source = 'proxy_v1'`, and the UI prints a **"derived
   proxy"** badge wherever a cost-derived figure appears. No such number is ever shown bare.
2. The UI accepts a **manual cost override** (`cost_source = 'user_override'`). This is the
   substantive point: the system is cost-source-agnostic, so a real SME supplying real cost
   data gets real results. The proxy exists to demonstrate the system, not to be believed.
3. `evaluation/run_eval.py` produces a **margin sensitivity table** — every recommendation
   recomputed at `assumed_margin ∈ {0.25, 0.35, 0.45}` — so the reader can see exactly how
   far conclusions move when the assumption moves.

**How the sweep is actually run, and the one caveat it carries.** The sweep does not
rebuild the database per margin. Because `unit_cost = median(price) × (1 − margin)`, the
median can be recovered from a stored cost and the formula re-applied, so each swept run
simply supplies the recomputed figure as a unit-cost override. The arithmetic is identical
to a rebuild. The caveat is that a swept row is therefore labelled
`cost_source = 'user_override'` rather than `'proxy_v1'` — the cost is still the proxy, at
a different margin, and the prompt will describe it as a figure the user supplied rather
than a derived estimate. The CSV carries `cost_source` on every row so the label travels
with the number. The 35% column is the base pass itself, which is genuinely `proxy_v1`.

A case that supplies its own unit cost is excluded from the sweep entirely: no margin
assumption can move a cost that was entered by hand.

---

## 2. Value-based pricing uses perceived quality, not willingness to pay

`value_based` compares our `product_score` against competitor scores (`ps1`, `ps2`, `ps3`).
These are review ratings, so the method measures **perceived quality relative to
competitors** — a proxy for value, not value itself.

Genuine value-based pricing requires willingness-to-pay or price-elasticity data. The
dataset contains neither, and elasticity modelling is explicitly out of scope.

The method's `assumptions` field states this in plain words, so the caveat travels with
every individual result rather than living only in this file.

---

## 3. Dynamic pricing omits inventory pressure

`dynamic` responds to a demand index derived from quantity sold. Real dynamic pricing also
responds to stock levels, warehouse costs and perishability. The dataset has no inventory
column, so that input is **omitted rather than fabricated**.

What the method does respond to is genuine: observed month-over-month demand movement.

---

## 4. The dataset is Brazilian e-commerce, not a European SME

Prices are in Brazilian reais from a 2017–2018 online marketplace. The target users
described in the project motivation are European SMEs.

This mismatch is stated rather than smoothed over. Two things make it tolerable: the four
pricing methods are **arithmetically market-agnostic** — they encode no currency or
jurisdiction — and the UI accepts cost and competitor overrides, so the system can be driven
entirely by an SME's own figures. The dataset demonstrates that the system works; it is not
evidence about any particular market.

---

## 5. Some products have too little history for a demand index

**Found while profiling the data, not anticipated in the original design.**

The demand index is `qty_last_period / median(qty_trailing_12)`. But history per product
ranges from **5 to 20 months** (median 13), so a full 12-month trailing window often does
not exist.

**What the code does.**

- The trailing window uses whatever periods exist, up to 12. The actual count is recorded in
  `PriceResult.inputs` as `trailing_periods`, so every result carries the strength of its
  own evidence.
- Below `MIN_PERIODS_FOR_DYNAMIC = 3` (`config.py`), the index is not meaningful. `dynamic`
  returns a warning instead of a confident price, and the UI marks it low-confidence.

A demand index computed from two observations is noise dressed as signal. Reporting the
window length converts a hidden weakness into a stated one.

---

## 6. "Competitors" are other products in the same category, not rival listings

**Found during the post-P1 audit. This is the most consequential data limitation after the
cost proxy, and it was not anticipated in the original design.**

`comp_1`, `comp_2` and `comp_3` look like competitor prices for the same product. They are
not. The evidence:

| Check | Result |
|---|---|
| Distinct competitor values that are also *some product's own price* | **100%** |
| …and within the same category | **100%** |
| Distinct competitor values across 2028 cells | only **191** |
| `comp_2` exactly equals our own `unit_price` | **46.9%** of rows |
| Median-of-3 anchor exactly equals our own price | **47.8%** of rows |
| Rows where all three competitors equal our own price | **16.4%** |
| Rows where at least one competitor differs | 83.6% |

So for each product-month the dataset appears to sample three prices from the pool of other
products **in the same category** — sometimes including the product itself. The 349.90
health item whose "competitor median" is 58.99 is not being undercut by 83%; it is being
compared to a different product.

**What this means for `competitor_based` pricing.** The method computes correctly, but what
it measures is *"price relative to other products in my category"*, not *"price relative to
rivals selling the same thing"*. Those are materially different claims, and only the first
is supported here. Two concrete consequences:

- For roughly half the rows the anchor **is** our own price, making the method circular and
  uninformative — the same failure mode as the cost proxy.
- For 20 of 52 products the per-product median anchor sits within 1% of our own median
  price; for the rest the gap ranges from −83% to +146%, which is implausible as same-product
  competition and is better read as category price dispersion.

**How the code contains it.**

1. `competitor_based` records `competitors_distinct_from_ours` in `PriceResult.inputs`, so
   every result carries the strength of its own evidence.
2. When the anchor lands within 1% of our current price the method emits a **warning** that
   the comparison is uninformative, and the UI marks it low-confidence.
3. Its `assumptions` field states the category-peer interpretation in plain words.
4. The UI accepts **manual competitor prices**, mirroring the cost override. As with cost,
   this is the substantive mitigation: a real SME entering real rival prices gets a real
   answer. The dataset demonstrates the mechanism, not the market.

---

## 7. Minor data handling notes

- **Date format is `DD-MM-YYYY`** (e.g. `01-05-2017`), always the first of a month. Parsed
  with `dayfirst=True`; the default parse silently reads months as days for days ≤ 12.
- **`holiday` is a count** of public holidays in that month, not a boolean flag.
- **Product attributes** (`weight_g`, `volume_cm3`, `photos_qty`, `latest_score`) are taken
  from each product's **most recent** period, since they are near-constant over time.
- **Competitor data is unpivoted** from `comp_1/2/3` into one row per competitor per period.
  A fourth competitor would therefore be a data change, not a schema change.
- **Ignored columns:** `product_name_lenght` and `product_description_lenght` (the
  dataset's own misspelling), `weekday`, `weekend`, `month`, `year`, and `s`. The first six
  are redundant or irrelevant to pricing; **`s` is undocumented upstream and is left out
  rather than guessed at**.

---

## 8. The groundedness check verifies numeric provenance, not meaning

Added in P4, when `groundedness.py` was built.

The checker answers one question: **did this number come from the engine?** It builds an
allow-set from every `PriceResult.recommended_price`, every value in `PriceResult.inputs`,
the `ProductFacts`, and the engine-computed `vs_current_pct` deltas, then verifies every
number in the model's prose and in its self-declared `cited_numbers` against it. Anything
unaccounted for means the narrative is withheld.

Three things it deliberately does **not** do, each of which would otherwise be read as a
stronger claim than the thesis makes:

1. **It does not check direction.** A negative engine figure is admitted in its positive
   form too, because prose carries the sign in words — a `vs_current_pct` of `-10.57` is
   normally written "10.6% below the current price", and demanding the minus sign would
   flag the natural phrasing. The consequence is that "10.6% **above** the current price"
   also passes. The number is the engine's; the direction is not verified.
   `test_the_checker_verifies_provenance_not_direction` pins this so it stays visible.
2. **It does not check that the reasoning is sound.** A model can cite only engine
   numbers and still draw a poor conclusion from them. Groundedness is a floor, not a
   quality measure. Recommendation quality is assessed separately in P5.
3. **It does not check unstated numbers.** A claim with no digits in it ("margins will
   improve") has nothing to verify and passes untouched.

Two tolerances are documented rather than tuned away:

- **1% relative tolerance**, with a floor of one cent, so a restatement of `35.09` as
  `35.1` is treated as rounding rather than invention. The allow-set also carries explicit
  roundings at 0, 1 and 2 decimal places.
- **`SAFE_LITERALS = {0, 1, 2, 3, 100}`**, generic rhetorical integers. "Of the 4 methods,
  2 are viable" is not a numeric claim about this product. Note that `4` is *not* in the
  set — it is admitted only because the engine happens to produce it.

The percentage form (`x × 100`) is added **only for values whose magnitude is at most 1**.
Scaling every number would admit `2599` for a `25.99` unit cost and widen the allow-set
until it stopped rejecting anything. `allowed_count` is reported on every run so the
allow-set's size travels with the pass-rate it produced.

A false failure costs a retry and, at worst, a withheld narrative with the deterministic
table still on screen. A false pass shows an unverified figure to a business owner as
though the engine had produced it. The checker is biased towards failing.
