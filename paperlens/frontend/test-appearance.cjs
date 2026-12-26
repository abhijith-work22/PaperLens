const { chromium } = require("playwright-core"),
  assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const p = await browser.newPage({ viewport: { width: 1350, height: 890 } });
    p.setDefaultTimeout(5000);
    await p.goto("http://127.0.0.1:5173/", { waitUntil: "networkidle" });
    assert.equal(await p.locator("html").getAttribute("data-design"), "midnight");
    const click = (name) =>
      p.getByRole("button", { name, exact: true }).click();
    for (const [id, name] of Object.entries({
      blue: "Cobalt",
      jade: "Lagoon",
      iris: "Iris",
      midnight: "Midnight",
      citrus: "Citrus",
      dawn: "Dawn",
      berry: "Berry",
      classic: "Classic",
    })) {
      await click("Dashboard styles");
      await click(name);
      await p.reload({ waitUntil: "networkidle" });
      assert.equal(await p.locator("html").getAttribute("data-design"), id);
      assert.equal(
        await p.locator(".dashboardHero").count(),
        id === "classic" ? 0 : 1,
      );
      await p.screenshot({ path: "../style-" + id + ".png" });
      await p.setViewportSize({ width: 375, height: 810 });
      assert(
        await p.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
      await p.setViewportSize({ width: 1350, height: 890 });
      await click("Toggle theme");
      assert(await p.locator("html.dark").count());
      await click("Toggle theme");
    }
    await p.setViewportSize({ width: 375, height: 810 });
    await click("Dashboard styles");
    await click("Cobalt");
    await p.waitForFunction(
      () =>
        getComputedStyle(document.querySelector("header .primary"))
          .backgroundColor === "rgb(34, 86, 216)",
    );
    await p.screenshot({ path: "../style-phone.png" });
    assert(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    console.log("PASS");
  } finally {
    await browser.close();
  }
})();
