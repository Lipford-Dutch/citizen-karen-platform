import { expect, test } from "@playwright/test";

test.skip(!process.env.E2E_FULL_STACK, "requires the Docker Compose application stack");

test("submits, tracks, retries, attaches evidence, and deletes through the real stack", async ({
  page,
  request,
}) => {
  const login = await request.post("/api/auth/demo/citizen");
  expect(login.ok()).toBeTruthy();
  const token = (await login.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const submitted = await request.post("/api/complaints", {
    headers,
    data: {
      agency: "fcc",
      full_name: "Synthetic Integration Citizen",
      email: "integration@example.com",
      phone_number: "+15555550199",
      complaint_type: "Unwanted calls or texts",
      description:
        "Synthetic full-stack test complaint used only to verify the Phase 2 container workflow.",
      consent: true,
      consent_version: "2026-08-23",
    },
  });
  expect(submitted.status()).toBe(201);
  const receipt = await submitted.json();
  const trackingId = receipt.tracking_id as string;

  await expect
    .poll(async () => {
      const status = await request.get(`/api/complaints/${trackingId}`, { headers });
      return (await status.json()).state;
    })
    .toBe("submitted");

  await page.goto("/");
  await page.evaluate(
    ([key, value]) => sessionStorage.setItem(key, value),
    ["citizen-karen-demo-token", token],
  );
  await page.goto(`/track?id=${encodeURIComponent(trackingId)}`);
  await expect(page.getByText(trackingId).first()).toBeVisible();

  const retry = await request.post(`/api/complaints/${trackingId}/retry`, { headers });
  expect(retry.ok()).toBeTruthy();
  await expect
    .poll(async () => {
      const status = await request.get(`/api/complaints/${trackingId}`, { headers });
      return (await status.json()).state;
    })
    .toBe("submitted");

  const evidence = await request.post(`/api/complaints/${trackingId}/evidence`, {
    headers,
    multipart: {
      evidence: {
        name: "phase2-proof.txt",
        mimeType: "text/plain",
        buffer: Buffer.from("synthetic Phase 2 integration evidence"),
      },
    },
  });
  expect(evidence.ok()).toBeTruthy();
  expect((await evidence.json()).scan_status).toBe("clean");

  const removed = await request.delete(`/api/complaints/${trackingId}`, { headers });
  expect(removed.ok()).toBeTruthy();
  const redacted = await request.get(`/api/complaints/${trackingId}`, { headers });
  expect((await redacted.json()).state).toBe("deleted");
});
