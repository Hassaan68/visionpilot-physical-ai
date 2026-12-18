import { expect, test } from "@playwright/test";

test("simulated device registration, closed-loop experiment, and report view", async ({
  page,
}) => {
  await page.goto("/");

  // Verify Simulation Mode banner is explicitly shown
  await expect(page.getByTestId("execution-mode-banner")).toContainText(/Simulation Mode/i);

  // Register a simulated underexposed camera via UI
  await page.getByLabel("Simulation scenario").selectOption("underexposed");
  await page.getByRole("button", { name: /Spawn Simulated Camera/i }).click();

  // Wait for device to register and appear with capability info
  await expect(page.getByText(/Simulated Camera \(underexposed\)/i).first()).toBeVisible();
  await expect(page.getByText(/EV Range/i).first()).toBeVisible();

  // Configure and launch LangGraph experiment
  await page.getByLabel("Experiment Name").fill("Playwright E2E Calibration");
  await page.getByLabel("Controller").selectOption("langgraph_agent");
  await page.getByRole("button", { name: /Start Experiment/i }).click();

  // Wait for closed-loop optimization to achieve objective and display report + captures
  await expect(page.getByText("Objective Met").first()).toBeVisible({ timeout: 25_000 });
  await expect(page.getByText(/Generated Experiment Report/i)).toBeVisible();
  await expect(
    page.getByText(/# VisionPilot Experiment Report: Playwright E2E Calibration/i)
  ).toBeVisible();

  // Verify real captured frame rendered and download links exist
  await expect(page.getByText(/Captured Frames/i)).toBeVisible();
  await expect(page.getByRole("link", { name: /MARKDOWN/i })).toBeVisible();
  await expect(page.getByRole("link", { name: /JSON/i })).toBeVisible();
  await expect(page.getByRole("link", { name: /CSV/i })).toBeVisible();
});
