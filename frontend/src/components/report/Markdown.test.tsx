import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Markdown } from "./Markdown";

const show = (text: string) => render(<Markdown text={text} />).container;

describe("images in a report", () => {
  it.each([
    "https://evil.example/p.png?q=secret",
    "http://evil.example/p.png",
    "//evil.example/p.png",
    "https:evil.example/p.png",
    `http://${location.hostname}:1/p.png`,
  ])("are not loaded from another server: %s", (src) => {
    const box = show(`Before ![A chart](${src}) after`);
    expect(box.querySelector("img")).toBeNull();
    const link = screen.getByRole("link", { name: "A chart" });
    expect(new URL(link.getAttribute("href")!).origin).not.toBe(
      location.origin,
    );
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noreferrer noopener");
  });

  it("stay on this server when a backslash imitates another one", () => {
    const img = show("![A chart](/\\\\evil.example/p.png)").querySelector(
      "img",
    );
    expect(new URL(img!.src).origin).toBe(location.origin);
  });

  it("are not loaded when the address is given as a reference", () => {
    const box = show("![A chart][c]\n\n[c]: https://evil.example/p.png");
    expect(box.querySelector("img")).toBeNull();
  });

  it("are named after the host without an alt text", () => {
    show("![](https://evil.example/p.png)");
    expect(
      screen.getByRole("link", { name: "evil.example" }).getAttribute("href"),
    ).toBe("https://evil.example/p.png");
  });

  it("do not put a link inside a link", () => {
    show("[![A chart](https://evil.example/p.png)](https://example.org/page)");
    const link = screen.getByRole("link", { name: "A chart" });
    expect(link.getAttribute("href")).toBe("https://example.org/page");
    expect(link.querySelector("a, img")).toBeNull();
  });

  it("are shown when they come from the app itself", () => {
    show("![Logo](/logo.svg)");
    expect(screen.getByRole("img", { name: "Logo" }).getAttribute("src")).toBe(
      "/logo.svg",
    );
  });
});
