import { API_ENABLED } from "@/lib/report/api";

export const SITE = {
  name: "LogitLab",
  url: "https://logitlab.vercel.app",
  githubUrl: "https://github.com/saidibnali19/logitlab",
  aboutHref: "#about",
  year: 2026,
  /** The one line that says what version 2 adds. Use it word for word wherever the page mentions version 2. */
  v2Line:
    "Planned for version 2: analysing your own CSV, and changing any choice LogitLab made.",
  /** Used instead of `v2Line` once the service is on, when choices can be changed: nothing is left to promise. */
  changeLine:
    "Where the report shows a button, you can switch to the alternative, and go back to the automatic choices at any time.",
  /** Where the example CSV came from, so the footer and README can credit it. */
  dataSource: {
    name: "Kaggle",
    url: "https://www.kaggle.com/datasets/aasheesh200/framingham-heart-study-dataset",
  },
  /**
   * The second example, a Kenyan phone survey. PLACEHOLDER: Said writes the exact credit wording
   * (who ran the survey, its name and year, and any link), and replaces the text below.
   */
  surveySource: {
    credit: "[Source credit for this survey to be added.]",
  },
  author: {
    name: "Said Ali",
    title: "Statistics graduate, aspiring data analyst",
    email: "saidbidhachiali@gmail.com",
    githubProfile: "https://github.com/saidibnali19",
    photo: "/images/said-ali.webp",
  },
} as const;

/** What the decision log says about choices: a promise in version 1, what works once the service is on. */
export const PLAN_LINE = API_ENABLED ? SITE.changeLine : SITE.v2Line;

/** What is still to come. Nothing is, once the service is on, so the page says no more about it. */
export const ROADMAP_LINE = API_ENABLED ? null : SITE.v2Line;
