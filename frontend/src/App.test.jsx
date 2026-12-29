import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import App from "./App";

const DRAFT = {
  subject: "Platform internship",
  greeting: "Hello,",
  body: "I built a REST API. I led a team of nine.",
  signature: "Lina",
  rewrites: 1,
  claims: [
    { sentence: "I built a REST API.", status: "supported", evidence: ["Built a REST API"], problem: "" },
    { sentence: "I led a team of nine.", status: "unsupported", evidence: [], problem: "Not in the resume: nine" }
  ]
};

const json = (data, status = 200) => new Response(JSON.stringify(data), { status });

// Answers each path with a function, so a test only lists what it needs.
let routes;
let requests;

class FakeEventSource {
  static CLOSED = 2;
  static last;
  listeners = {};
  constructor(url) {
    this.url = url;
    FakeEventSource.last = this;
  }
  addEventListener(name, listener) {
    this.listeners[name] = listener;
  }
  close() {}
}

beforeEach(() => {
  requests = [];
  routes = {
    "/config": () => json({ demo: false }),
    "/auth/gmail/status": () => json({ connected: true, email: "me@example.com" }),
    "/generate-email/from-file": () => json(DRAFT)
  };
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal("EventSource", FakeEventSource);
  vi.stubGlobal("fetch", async (url, options) => {
    const path = url.replace(/^https?:\/\/[^/]+/, "");
    requests.push({ path, options });
    return routes[path](options);
  });
});

afterEach(cleanup);

const button = (name) => screen.getByRole("button", { name });
const sentTo = (path) => requests.filter((request) => request.path === path);

const writeExampleDraft = async (user) => {
  await user.click(button("Use the example"));
  await user.click(button("Generate email"));
  await screen.findByText("1 statement to review, 1 proven by your resume");
};

test("the example goes to the server and each claim shows its proof", async () => {
  const user = userEvent.setup();
  render(<App />);
  await screen.findByText("Connected as me@example.com");

  await writeExampleDraft(user);

  const form = sentTo("/generate-email/from-file")[0].options.body;
  expect(form.get("resume_file").name).toBe("example-resume.txt");
  expect(form.get("company_description")).toContain("Nordic Ledger");
  expect(screen.getByLabelText("Email body").value).toBe(`Hello,\n\n${DRAFT.body}\n\nLina`);
  expect(screen.getByText("Built a REST API")).toBeTruthy();
  expect(screen.getByText("Not in the resume: nine")).toBeTruthy();
});

test("editing the draft marks the claim check as out of date", async () => {
  const user = userEvent.setup();
  render(<App />);
  await writeExampleDraft(user);

  await user.type(screen.getByLabelText("Email body"), "!");

  expect(screen.getByText(/draft changed since the last check/)).toBeTruthy();
  expect(screen.queryByText("Not proven")).toBeNull();
  expect(button("Check again").disabled).toBe(false);
});

test("a second email to the same contact needs a deliberate choice", async () => {
  const user = userEvent.setup();
  routes["/auth/gmail/send"] = ({ body }) =>
    JSON.parse(body).allow_duplicate
      ? json({ id: "1" })
      : json({ detail: "You already emailed this contact." }, 409);
  render(<App />);
  await writeExampleDraft(user);
  await user.type(screen.getByLabelText("To"), "hr@example.com");

  await user.click(button("Send with Gmail"));
  await screen.findByText("You already emailed this contact.");
  await user.click(button("Send anyway"));

  await screen.findByText("Email sent successfully with Gmail.");
  expect(sentTo("/auth/gmail/send")).toHaveLength(2);
});

test("the demo never offers or calls Gmail", async () => {
  const user = userEvent.setup();
  routes["/config"] = () => json({ demo: true });
  render(<App />);
  await screen.findByText(/Sending is switched off in this demo/);

  await writeExampleDraft(user);
  await user.click(button("Copy email"));

  await waitFor(() => expect(button("Copied")).toBeTruthy());
  expect(await navigator.clipboard.readText()).toContain("Platform internship");
  expect(screen.queryByRole("button", { name: /Gmail/ })).toBeNull();
  expect(requests.some(({ path }) => path.startsWith("/auth"))).toBe(false);
});

test("the demo limit is explained to the visitor", async () => {
  const user = userEvent.setup();
  routes["/generate-email/from-file"] = () => json({ detail: "Try again tomorrow." }, 429);
  render(<App />);

  await user.click(button("Use the example"));
  await user.click(button("Generate email"));

  expect((await screen.findByRole("alert")).textContent).toBe("Try again tomorrow.");
});

test("a batch fills in live and only proven drafts are selected and sent", async () => {
  const user = userEvent.setup();
  const row = (index, company, claims) => ({
    index,
    company,
    worksheet: "Sheet",
    row_number: index + 2,
    internship_subject: "Software",
    recipient: `${company.toLowerCase()}@example.com`,
    status: claims ? "done" : "queued",
    error: "",
    email: claims && { ...DRAFT, claims }
  });
  routes["/example-internships.xlsx"] = () => new Response("workbook");
  routes["/bulk-jobs"] = () => json({ job_id: "job", total: 2, skipped: [] }, 202);
  routes["/auth/gmail/send"] = () => json({ id: "1" });
  vi.stubGlobal("confirm", () => true);
  render(<App />);
  await user.click(button("Use the example"));
  await user.click(button("Use the example workbook"));
  await screen.findByText("Selected: example-internships.xlsx");
  await user.click(button("Generate drafts"));
  await waitFor(() => expect(FakeEventSource.last?.url).toContain("/bulk-jobs/job/events"));

  const push = (rows) => FakeEventSource.last.onmessage({ data: JSON.stringify({ rows }) });
  push([row(0, "Aster"), row(1, "Cedar")]);
  await screen.findByText("0 of 2 ready");
  push([row(0, "Aster", [DRAFT.claims[0]]), row(1, "Cedar", DRAFT.claims)]);
  await screen.findByText("2 of 2 ready");
  FakeEventSource.last.listeners.finished();

  await user.click(button("Select drafts with proven claims"));
  await user.click(button("Send selected (1)"));

  const panel = button("Generate drafts").closest("section");
  await within(panel).findByText("Sent 1 email.");
  const sent = sentTo("/auth/gmail/send").map(({ options }) => JSON.parse(options.body).recipient);
  expect(sent).toEqual(["aster@example.com"]);
});
