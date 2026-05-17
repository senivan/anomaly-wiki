import { expect, test } from "@playwright/test";
import {
  authenticate,
  createPage,
  linkMediaAssets,
  loginApi,
  password,
  promoteUser,
  publishPage,
  registerUser,
  transitionStatus,
  uniqueId,
  uploadMediaAsset,
} from "./helpers";

test("editor publishes a review-state page from the UI", async ({ page, request }) => {
  const researcher = await registerUser(request);
  const editor = await registerUser(request);
  promoteUser(editor.email, "Editor");

  const researcherToken = await loginApi(request, researcher.email);
  const editorToken = await loginApi(request, editor.email);
  const { slug, state } = await createPage(request, researcherToken, {
    title: `E2E Review ${uniqueId("publish")}`,
    content: "## Review\n\nReady for editor approval.",
  });
  await transitionStatus(request, researcherToken, state.page.id, state.page.version, "Review");

  await authenticate(page, editorToken);
  await page.goto(`/wiki/${slug}`);
  await expect(page.getByRole("button", { name: /Publish/ })).toBeVisible();
  await page.getByRole("button", { name: /Publish/ }).click();
  await expect(page.getByRole("definition").filter({ hasText: /^Published$/ })).toBeVisible();
});

test("admin changes a user role and the new role takes effect on next login", async ({ page, request }) => {
  const admin = await registerUser(request);
  const researcher = await registerUser(request);
  promoteUser(admin.email, "Admin");
  const adminToken = await loginApi(request, admin.email);

  await authenticate(page, adminToken);
  await page.goto("/admin");
  const row = page.getByRole("row").filter({ hasText: researcher.email });
  await expect(row).toBeVisible();
  await row.getByRole("combobox").selectOption("Editor");
  await row.getByRole("button", { name: "Apply" }).click();
  await expect(row.getByRole("combobox")).toHaveValue("Editor");
  await expect(page.getByText("Role changes take effect on the user's next login")).toBeVisible();

  await page.locator(".topbar__user button").click();
  await page.waitForURL("/");
  await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();
  await page.goto("/login");
  await page.getByLabel("Email").fill(researcher.email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Editor · L2")).toBeVisible();
});

test("media library uploads real assets and does not show fixture mocks", async ({ page, request }) => {
  const researcher = await registerUser(request);
  const token = await loginApi(request, researcher.email);
  const fileName = `${uniqueId("asset")}.txt`;

  await authenticate(page, token);
  await page.goto("/media");
  await expect(page.getByText("AN-047_funnel_perimeter_01.jpg")).toHaveCount(0);
  await page.getByLabel("Upload media file").setInputFiles({
    name: fileName,
    mimeType: "text/plain",
    buffer: Buffer.from("playwright media fixture\n"),
  });
  await expect(page.getByText(fileName)).toBeVisible();
});

test("authenticated draft wiki markdown image loads", async ({ page, request }) => {
  const researcher = await registerUser(request);
  const token = await loginApi(request, researcher.email);
  const svgName = `${uniqueId("draft-image")}.svg`;
  const asset = await uploadMediaAsset(request, token, {
    name: svgName,
    mimeType: "image/svg+xml",
    buffer: Buffer.from(
      `<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect width="16" height="16" fill="#2f6bff"/></svg>`,
    ),
  });
  const { slug, state } = await createPage(request, token, {
    title: `E2E Draft Image ${uniqueId("draft")}`,
    content: `## Evidence\n\n![linked draft image](/media/${asset.id})`,
  });
  await linkMediaAssets(request, token, state, [asset.id]);

  await authenticate(page, token);
  await page.goto(`/wiki/${slug}`);
  const image = page.locator(".prose img").first();
  await expect(image).toBeVisible();
  await expect.poll(() => image.evaluate((img) => (img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
});

test("anonymous public wiki markdown image loads through public proxy", async ({ page, request }) => {
  const researcher = await registerUser(request);
  const token = await loginApi(request, researcher.email);
  const svgName = `${uniqueId("public-image")}.svg`;
  const asset = await uploadMediaAsset(request, token, {
    name: svgName,
    mimeType: "image/svg+xml",
    buffer: Buffer.from(
      `<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><circle cx="8" cy="8" r="8" fill="#178a4f"/></svg>`,
    ),
  });
  const { slug, state } = await createPage(request, token, {
    title: `E2E Public Image ${uniqueId("public")}`,
    content: `## Evidence\n\n![linked public image](/media/${asset.id})`,
  });
  const linkedState = await linkMediaAssets(request, token, state, [asset.id]);
  await publishPage(request, token, linkedState);

  await page.goto(`/wiki/${slug}`);
  const image = page.locator(".prose img").first();
  await expect(image).toBeVisible();
  await expect(image).toHaveAttribute(
    "src",
    new RegExp(`/pages/slug/${slug}/media/${asset.id}/content$`),
  );
  await expect.poll(() => image.evaluate((img) => (img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
});
