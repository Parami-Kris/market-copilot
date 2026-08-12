# How This App's Risk Model Works

## What does the "risk tier" (Low / Medium / High) mean?
It's the output of a machine-learning model trained on years of historical
NSE price data, not an opinion from the AI assistant. The model looks at a
stock's current volatility, its beta versus the Nifty 50, how closely it's
moving with its sector peers, and the India VIX (a market-wide fear gauge),
and predicts how volatile the stock is likely to be over the next 21 trading
days. That predicted number is then bucketed into Low, Medium, or High
relative to the rest of the Nifty 50 universe.

## Is this the same as a "buy" or "sell" signal?
No. The risk tier describes expected price *turbulence*, not direction. A
"High" risk stock could go up sharply or down sharply — the model isn't
predicting which. It's meant to answer "how bumpy is this likely to be,"
not "should I buy this."

## What data does the model use?
Daily price history for NSE-listed stocks, the Nifty 50 index, and the
India VIX, going back to 2015. It does not use news, social sentiment, or
company filings — those are handled by the separate stock-research feature.

## Why does the model use trailing volatility, beta, and sector correlation
specifically?
These are standard, well-established inputs for volatility forecasting in
quantitative finance: trailing volatility because volatility tends to
cluster (calm periods stay calm, turbulent periods stay turbulent in the
near term), beta because a stock's sensitivity to the overall market shapes
how much index-level moves get amplified into it, and sector correlation
because sector-wide stress (e.g. a rate-sensitive shock hitting all banks at
once) often shows up before it's visible in a single stock's own price
history.

## How accurate is it?
On a held-out period of data the model wasn't trained on, it predicts
21-day-forward volatility more accurately than simply assuming "next
month will look like last month" (a naive persistence baseline) — by
roughly 10% lower error. It's a genuine statistical edge, not a large one;
treat the tier as one input among several, not a guarantee.
