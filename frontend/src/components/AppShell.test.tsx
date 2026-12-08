/**
 * AppShell.css census (11-09, D-299, R-11-6, A-11-12): below 480px of viewport height the
 * header's block padding drops to --space-sm on every view. jsdom has no layout, so the
 * stylesheet is parsed; the pixel outcome (93 -> 60 at >= 640 wide) is measured by 11-13.
 */

import { cleanup, fireEvent, render, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";

import { AppShell } from "./AppShell.tsx";

import shellCss from "./AppShell.css?raw";
import tokensCss from "../styles/tokens.css?raw";

const css = shellCss.replace(/\/\*[\s\S]*?\*\//g, "");

const decls = (body: string) =>
  body.split(";").map((d) => d.replace(/\s+/g, " ").trim()).filter(Boolean);

function mediaBlock(prelude: string): { start: number; body: string } | null {
  const start = css.indexOf(`@media ${prelude} {`);
  if (start < 0) return null;
  let depth = 0;
  for (let i = css.indexOf("{", start); i < css.length; i++) {
    if (css[i] === "{") depth++;
    else if (css[i] === "}" && --depth === 0) {
      return { start, body: css.slice(css.indexOf("{", start) + 1, i) };
    }
  }
  return null;
}

function rulesOf(src: string) {
  return Array.from(src.matchAll(/([^{}]+)\{([^{}]*)\}/g)).map((m) => ({
    selector: m[1]!.trim(),
    body: m[2]!,
  }));
}

describe("AppShell.css short-viewport header (D-299, R-11-6, A-11-12)", () => {
  it("a max-height: 479px block sets only the header's block padding to --space-sm", () => {
    const short = mediaBlock("(max-height: 479px)");
    expect(short).not.toBeNull();
    const rules = rulesOf(short!.body);
    expect(rules.map((r) => r.selector)).toEqual([".app-header__inner"]);
    expect(decls(rules[0]!.body)).toEqual(["padding-block: var(--space-sm)"]);
    expect(tokensCss).toContain("--space-sm:");
  });

  it("the short block follows both width blocks, so it wins by source order", () => {
    const short = mediaBlock("(max-height: 479px)")!;
    const at640 = mediaBlock("(min-width: 640px)");
    const at1024 = mediaBlock("(min-width: 1024px)");
    expect(at640).not.toBeNull();
    expect(at1024).not.toBeNull();
    expect(short.start).toBeGreaterThan(at640!.start);
    expect(short.start).toBeGreaterThan(at1024!.start);
    expect((css.match(/max-height: 479px/g) ?? []).length).toBe(1);
  });

  it("the width rules are unchanged: phone --space-md, >= 640 --space-lg", () => {
    const base = rulesOf(css.slice(0, css.indexOf("@media"))).find(
      (r) => r.selector === ".app-header__inner",
    )!;
    expect(decls(base.body)).toContain("padding: var(--space-md) var(--space-md)");
    const wide = rulesOf(mediaBlock("(min-width: 640px)")!.body).find(
      (r) => r.selector === ".app-header__inner",
    )!;
    expect(decls(wide.body)).toContain("padding: var(--space-lg)");
  });
});

afterEach(cleanup);

describe("AppShell header wordmark (D-01, D-04)", () => {
  const mount = () =>
    render(
      <MemoryRouter initialEntries={["/sessions"]}>
        <AppShell>
          <p>body</p>
        </AppShell>
      </MemoryRouter>,
    );

  it("renders one PROWL svg inside the wordmark span", () => {
    const { container } = mount();
    const svgs = container.querySelectorAll('[data-testid="app-header"] svg[role="img"]');
    expect(svgs.length).toBe(1);
    expect(svgs[0]!.getAttribute("aria-label")).toBe("PROWL");
    expect(svgs[0]!.closest(".app-header__wordmark")).not.toBeNull();
  });

  it("is non-interactive: outside any link and outside the nav, no loose text", () => {
    const { container } = mount();
    const svg = container.querySelector('[data-testid="app-header"] svg[role="img"]')!;
    expect(svg.closest("a")).toBeNull();
    expect(svg.closest("nav")).toBeNull();
    const span = container.querySelector(".app-header__wordmark")!;
    expect(span.textContent!.trim()).toBe("");
  });

  it("keeps four nav links and exactly one active", () => {
    const { container } = mount();
    expect(container.querySelectorAll(".app-header__nav a").length).toBe(4);
    expect(container.querySelectorAll(".app-header__nav a[aria-current]").length).toBe(1);
  });
});

describe("AppShell theme control (D-675, D-737)", () => {
  afterEach(() => {
    cleanup();
    delete document.documentElement.dataset.theme;
  });

  it("renders the control after the nav and Dark sets data-theme", () => {
    const { container } = render(
      <MemoryRouter initialEntries={["/sessions"]}>
        <AppShell>
          <p>x</p>
        </AppShell>
      </MemoryRouter>,
    );
    const nav = container.querySelector(".app-header__nav")!;
    const theme = container.querySelector(".app-header__theme")!;
    expect(nav.compareDocumentPosition(theme) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(theme as HTMLElement).getAllByRole("button")).toHaveLength(3);
    fireEvent.click(within(theme as HTMLElement).getByRole("button", { name: "Dark" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("the theme slot takes its own row on phone and joins the header row from 640", () => {
    const base = rulesOf(css.slice(0, css.indexOf("@media"))).find(
      (r) => r.selector === ".app-header__theme",
    )!;
    expect(decls(base.body)).toEqual(["flex-basis: 100%"]);
    const wide = rulesOf(mediaBlock("(min-width: 640px)")!.body).find(
      (r) => r.selector === ".app-header__theme",
    )!;
    expect(decls(wide.body)).toEqual(["flex-basis: auto"]);
  });
});

describe("AppShell.css wordmark span is layout-only (D-05, Pitfall 3)", () => {
  const all = [
    ...rulesOf(css.slice(0, css.indexOf("@media"))),
    ...rulesOf(mediaBlock("(min-width: 640px)")!.body),
  ].filter((r) => r.selector === ".app-header__wordmark");

  it("every .app-header__wordmark rule declares only flex-basis (100% then auto)", () => {
    expect(all.map((r) => decls(r.body))).toEqual([["flex-basis: 100%"], ["flex-basis: auto"]]);
  });

  it("declares no typography, colour or alignment", () => {
    const banned =
      /(font-family|font-size|font-weight|line-height|letter-spacing|color|text-align|justify-content)\s*:/;
    for (const r of all) expect(r.body).not.toMatch(banned);
  });

  it("has no .wordmark selector (sizing belongs to Wordmark.css)", () => {
    expect(css).not.toMatch(/(^|[\s,}])\.wordmark\b/);
  });
});

describe("AppShell PQC link carries the session key (D-403)", () => {
  afterEach(cleanup);
  const hrefAt = (url: string) => {
    cleanup();
    const { getByRole } = render(
      <MemoryRouter initialEntries={[url]}>
        <AppShell>
          <p>x</p>
        </AppShell>
      </MemoryRouter>,
    );
    return getByRole("link", { name: "PQC posture" }).getAttribute("href");
  };

  it("adds k on a session route", () => {
    expect(hrefAt("/sessions/3/map?k=ref-drive-2025")).toBe("/sessions/3/pqc?k=ref-drive-2025");
  });

  it("is unchanged without k, and off a session route", () => {
    expect(hrefAt("/sessions/3/map")).toBe("/sessions/3/pqc");
    expect(hrefAt("/query?k=zz")).toBe("/pqc");
  });

  it("URL-encodes the key", () => {
    expect(hrefAt("/sessions/3/map?" + new URLSearchParams({ k: "a b&c" }).toString())).toBe(
      "/sessions/3/pqc?" + new URLSearchParams({ k: "a b&c" }).toString(),
    );
  });
});

describe("AppShell fill modifiers belong to the two map routes only (19-20)", () => {
  afterEach(cleanup);
  const shellAt = (url: string) => {
    cleanup();
    const { getByTestId } = render(
      <MemoryRouter initialEntries={[url]}>
        <AppShell>
          <p>x</p>
        </AppShell>
      </MemoryRouter>,
    );
    return {
      main: getByTestId("app-main").className,
      shell: getByTestId("app-main").parentElement?.className,
    };
  };

  it.each(["/sessions/3/map", "/compare/map?k=a&k=b"])("fills the viewport on %s", (url) => {
    const r = shellAt(url);
    expect(r.main).toBe("app-main app-main--fill");
    expect(r.shell).toBe("app-shell app-shell--fill");
  });

  it.each(["/compare?k=a&k=b", "/sessions/3/networks", "/sessions"])("does not fill on %s", (url) => {
    const r = shellAt(url);
    expect(r.main).toBe("app-main");
    expect(r.shell).toBe("app-shell");
  });
});

/*
 * N-06 / D-771: the artboards draw Sessions as the active link on the comparison routes, and
 * D-185's "exactly one entry is active on every route" had no branch for them. The computed
 * colour on the built bundle is the Sessions link's colour on /app/sessions (29-25 SUMMARY).
 */
describe("AppShell Sessions is active on the comparison routes (N-06, D-771, D-185)", () => {
  const K = "k=a&k=b";
  const at = (url: string) =>
    render(
      <MemoryRouter initialEntries={[url]}>
        <AppShell>
          <p>body</p>
        </AppShell>
      </MemoryRouter>,
    );
  const current = (container: HTMLElement) =>
    Array.from(container.querySelectorAll(".app-header__nav a[aria-current]")).map(
      (a) => a.textContent,
    );

  for (const url of [`/compare?${K}`, `/compare/map?${K}`, `/compare?${K}&status=changed`]) {
    it(`${url} marks Sessions, and only Sessions, as the current page`, () => {
      const { container } = at(url);
      const sessions = Array.from(container.querySelectorAll(".app-header__nav a")).find(
        (a) => a.textContent === "Sessions",
      )!;
      expect(sessions.getAttribute("aria-current")).toBe("page");
      expect(sessions.classList.contains("app-header__link--active")).toBe(true);
      expect(current(container)).toEqual(["Sessions"]);
      expect(container.querySelectorAll(".app-header__link--active")).toHaveLength(1);
    });
  }

  it("control: /query still marks Query only", () => {
    const { container } = at("/query");
    expect(current(container)).toEqual(["Query"]);
  });
});
