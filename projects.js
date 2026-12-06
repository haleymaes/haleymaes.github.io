/*
 * The six case studies: the single source for the homepage nodes, the preview
 * card and the work section.
 *
 * Content comes from the live case-study pages (titles, tools, summaries) and
 * every number is one those pages already publish. Nothing here is estimated.
 *
 *   label    node title, one entry per line
 *   summary  one short line for the hero card; description is the longer
 *            version used in Selected works
 *   featured the study the hero card shows first (and returns to)
 *   tools    skills named on the case study
 *   preview  a small chart of figures from the case study
 *             kind: "area" (a series), "bars" (vertical), "hbars" (horizontal),
 *                   "change" (signed percentages), "pair" (before → after)
 *   slot     position in the hero: l1–l3 down the left, r1–r3 down the right
 *
 * The list is in display order: 01–06 here is the order of the hero nodes
 * (left column, then right), the Tab order and the Selected works grid.
 */
(() => {
  window.ORBIT_PROJECTS = Object.freeze([
    {
      id: "01",
      slot: "l1",
      featured: true,
      title: "Accounts Receivable Aging Analysis",
      label: ["A/R Aging"],
      kicker: "Excel · Financial reporting",
      tools: ["Excel", "A/R aging", "Collections"],
      summary: "An Excel follow-up queue for a dental practice. Across two snapshots, 90+ day A/R went from 31.4% to 18.7% of the open balance.",
      description: "Built an Excel follow-up queue for a dental practice. Across two snapshots, the 90+ day share of open A/R went from 31.4% to 18.7%.",
      href: "projects/ar-tracker.html",
      preview: {
        kind: "pair",
        caption: "90+ day share of open A/R, two snapshots",
        unit: "%",
        items: [{ label: "Earlier snapshot", value: 31.4 }, { label: "Later snapshot", value: 18.7 }]
      }
    },
    {
      id: "02",
      slot: "l2",
      title: "U.S. Retail & E-Commerce Forecasting",
      label: ["U.S. Retail", "& E-Commerce Forecasting"],
      kicker: "SQL · Python · Forecasting",
      tools: ["SQL", "Python", "Forecasting"],
      summary: "Monthly U.S. retail sales, e-commerce share shift, and walk-forward forecasting. Trailing YoY drift beat three fancier models.",
      description: "Monthly U.S. retail sales, e-commerce share shift, and walk-forward forecasting on Census MRTS data. Trailing YoY drift beat three fancier models: 1.61% forecast error across 24 origins tested.",
      href: "projects/us-retail-forecasting/",
      preview: {
        kind: "area",
        caption: "Monthly retail & food services sales ($), Oct 2024 – Sep 2026",
        format: { prefix: "$", scale: 1e6, suffix: "M", decimals: 0 },
        ticks: [650e6, 700e6, 750e6],
        axis: [[0, "Oct 24"], [6, "Apr 25"], [12, "Oct 25"], [18, "Apr 26"], [23, "Sep 26"]],
        values: [691772, 694948, 754951, 629000, 605151, 698449, 696120, 723761, 688978, 715687, 715547, 680630,
          712145, 704758, 780707, 640890, 625789, 727278, 722302, 760550, 741344, 749221, 751781, 728961]
      }
    },
    {
      id: "03",
      slot: "l3",
      title: "Transaction Anomaly Detection",
      label: ["Transaction", "Anomaly Detection"],
      kicker: "DuckDB SQL · Fraud operations",
      tools: ["DuckDB", "SQL", "Window functions"],
      summary: "Rules plus a statistical score on simulated PaySim payments: 886 frauds caught versus 531, at 200 reviews a day.",
      description: "Scoring caught 886 fraud cases versus 531 with rules alone on simulated holdout data, at the same 200 reviews per day.",
      href: "projects/transaction-anomaly.html",
      preview: {
        kind: "bars",
        caption: "Holdout fraud recall at 200 alerts per day",
        format: { suffix: "%", decimals: 2 },
        items: [
          { label: "Existing flag", value: 0.27 },
          { label: "Rules", value: 20.49 },
          { label: "Rules + score", value: 34.18 }
        ]
      }
    },
    {
      id: "04",
      slot: "r1",
      title: "Nike Revenue & Channel Performance",
      label: ["Nike Revenue", "& Channels"],
      kicker: "Tableau · Financial performance",
      tools: ["Tableau", "10-K analysis", "Channel mix"],
      summary: "A Tableau story on Nike’s public FY2025 10-K: revenue, inventory and the channel mix.",
      description: "A Tableau story built on Nike's public FY2025 10-K: revenue, inventory and which channels still deserve inventory depth.",
      href: "projects/nike.html",
      preview: {
        kind: "change",
        caption: "FY2025 change from the year before, per the 10-K",
        items: [
          { label: "Revenue", value: -10 },
          { label: "Wholesale", value: -7 },
          { label: "Direct", value: -13 }
        ]
      }
    },
    {
      id: "05",
      slot: "r2",
      title: "Budget vs. Actuals & Variance Analysis",
      label: ["Budget vs. Actuals", "& Variance Analysis"],
      kicker: "SQL · Python · Budget variance",
      tools: ["SQL", "Python", "Budget variance"],
      summary: "Municipal budget reconciliation, mid-year revisions, and department variance. $24.6B in unbudgeted utility spend isolated before scoring variance.",
      description: "Municipal budget reconciliation, mid-year revisions, and department variance on Los Angeles open data. Nine major General Fund departments ran over adopted budget five years in a row (FY2022–FY2026).",
      href: "projects/budget-variance-analysis/",
      preview: {
        kind: "hbars",
        caption: "FY2026 actual vs adopted, repeat overrun departments (%)",
        format: { suffix: "%", decimals: 1 },
        items: [
          { label: "General Services", value: 25.5 },
          { label: "Fire", value: 10.2 },
          { label: "Non-Dept. General", value: 6.2 },
          { label: "Liability Claims", value: 5.5 }
        ]
      }
    },
    {
      id: "06",
      slot: "r3",
      title: "Film Revenue & Genre Analysis",
      label: ["Film Revenue", "& Genre"],
      kicker: "Python · Exploratory analysis",
      tools: ["Python", "pandas", "EDA"],
      summary: "About 10,000 TMDb titles: inflation-adjusted revenue by budget, popularity, genre and year.",
      description: "About 10,000 TMDb titles: inflation-adjusted revenue against budget, popularity, genre and release year. Association, not a recipe for a hit.",
      href: "projects/tmdb-revenue.html",
      preview: {
        kind: "hbars",
        caption: "Median inflation-adjusted revenue by genre",
        format: { prefix: "$", suffix: "M", decimals: 0 },
        items: [
          { label: "Animation", value: 149 },
          { label: "Adventure", value: 115 },
          { label: "Comedy", value: 47 }
        ]
      }
    }
  ]);
})();
