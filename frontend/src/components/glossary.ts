// One-line, jargon-free definitions for every metric the cards show. The
// point of the app is that nobody has to already know these.
export const GLOSSARY = {
  predicted_vol: {
    term: "Predicted volatility",
    text: "How much the model expects the price to swing over the next ~month, as a yearly percentage. Higher means a bumpier ride.",
  },
  vol_21d: {
    term: "Volatility",
    text: "How much the price has been swinging day to day recently. 20% means a typical year could move it about 20% either way.",
  },
  beta: {
    term: "Beta",
    text: "How strongly the stock moves with the Nifty. 1.0 moves with the market; 1.5 moves about 50% more; below 1 is calmer.",
  },
  sector_corr: {
    term: "Sector correlation",
    text: "How closely it moves with similar companies. Near 1 means one piece of sector news can hit them all at once.",
  },
  vix: {
    term: "India VIX",
    text: "The market's 'fear gauge': expected Nifty swings over the next month. Roughly, under 15 is calm and above 20 is nervous.",
  },
  pe: {
    term: "P/E ratio",
    text: "Price divided by yearly profit per share: how many rupees you pay for each rupee the company earns. Trailing uses last year, forward uses next year's estimate.",
  },
  eps: {
    term: "EPS",
    text: "Earnings per share: the company's yearly profit split across every share.",
  },
  market_cap: {
    term: "Market cap",
    text: "What the whole company is worth on the stock market: share price × number of shares.",
  },
  margin: {
    term: "Profit margin",
    text: "Of every ₹100 in sales, how much is left as profit after all costs.",
  },
  revenue: {
    term: "Revenue",
    text: "Total sales in the quarter, before any costs are taken out.",
  },
  net_income: {
    term: "Net income",
    text: "Profit left in the quarter after every cost, interest and tax.",
  },
  target: {
    term: "Analyst target",
    text: "The average price analysts expect in about a year. It's an opinion, often wrong, not a promise.",
  },
} satisfies Record<string, { term: string; text: string }>;

export type GlossaryId = keyof typeof GLOSSARY;
