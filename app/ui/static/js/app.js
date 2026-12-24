/* Returns & Refund Review Console — Frontend Controller */

const state = {
  loadedOrder: null,
  seededRequest: null,
  clockDate: document.getElementById("requestDateInput").value,
  evalBundle: null,
};

const els = {
  reviewerName: document.getElementById("reviewerName"),
  orderIdInput: document.getElementById("orderIdInput"),
  orderSelect: document.getElementById("orderSelect"),
  searchOrderBtn: document.getElementById("searchOrderBtn"),
  lookupError: document.getElementById("lookupError"),
  orderStatusBadge: document.getElementById("orderStatusBadge"),
  orderInfoBody: document.getElementById("orderInfoBody"),
  customerMessage: document.getElementById("customerMessage"),
  productCondition: document.getElementById("productCondition"),
  requestDateInput: document.getElementById("requestDateInput"),
  proofAvailable: document.getElementById("proofAvailable"),
  packagingAvailable: document.getElementById("packagingAvailable"),
  evaluateForm: document.getElementById("evaluateForm"),
  evaluateBtn: document.getElementById("evaluateBtn"),
  evaluateBtnText: document.getElementById("evaluateBtnText"),
  evaluateSpinner: document.getElementById("evaluateSpinner"),
  evaluationResults: document.getElementById("evaluationResults"),
  decisionBadge: document.getElementById("decisionBadge"),
  ruleReasonText: document.getElementById("ruleReasonText"),
  ruleMetricsGrid: document.getElementById("ruleMetricsGrid"),
  ruleChecksList: document.getElementById("ruleChecksList"),
  policyVersionTag: document.getElementById("policyVersionTag"),
  policyMetaGrid: document.getElementById("policyMetaGrid"),
  clausesContainer: document.getElementById("clausesContainer"),
  llmModeBadge: document.getElementById("llmModeBadge"),
  offlineWarning: document.getElementById("offlineWarning"),
  aiExplanation: document.getElementById("aiExplanation"),
  policyRefsRow: document.getElementById("policyRefsRow"),
  customerReplyEditor: document.getElementById("customerReplyEditor"),
  copyReplyBtn: document.getElementById("copyReplyBtn"),
  regenerateBtn: document.getElementById("regenerateBtn"),
  overrideFields: document.getElementById("overrideFields"),
  overrideDecisionSelect: document.getElementById("overrideDecisionSelect"),
  overrideReasonInput: document.getElementById("overrideReasonInput"),
  saveReviewAlert: document.getElementById("saveReviewAlert"),
  saveReviewBtn: document.getElementById("saveReviewBtn"),
  historyDecisionFilter: document.getElementById("historyDecisionFilter"),
  historyOrderFilter: document.getElementById("historyOrderFilter"),
  refreshHistoryBtn: document.getElementById("refreshHistoryBtn"),
  historyTableBody: document.getElementById("historyTableBody"),
  toastContainer: document.getElementById("toastContainer"),
};

function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showToast(message, type = "info") {
  const toast = document.createElement("div");
  toast.className = `toast toast-${type}`;
  toast.textContent = message;
  els.toastContainer.appendChild(toast);
  setTimeout(() => toast.remove(), 3500);
}

function setLoading(isLoading) {
  els.evaluateBtn.disabled = isLoading;
  els.regenerateBtn.disabled = isLoading;
  els.evaluateSpinner.classList.toggle("hidden", !isLoading);
  els.evaluateBtnText.textContent = isLoading
    ? "Evaluating Eligibility & Generating Draft..."
    : "Evaluate Return & Generate Draft";
}

async function loadOrdersList() {
  try {
    const res = await fetch("/api/orders");
    const data = await res.json();
    const orders = data.orders || [];
    els.orderSelect.innerHTML =
      '<option value="">-- Select order --</option>' +
      orders
        .map(
          (o) =>
            `<option value="${esc(o.order_id)}">${esc(o.order_id)} (${esc(o.region)} / ${esc(
              o.purchase_channel
            )})</option>`
        )
        .join("");
  } catch (err) {
    console.error("Failed to load orders list:", err);
  }
}

async function lookupOrder(orderId) {
  const cleaned = (orderId || "").trim();
  if (!cleaned) return;

  els.orderIdInput.value = cleaned;
  els.lookupError.classList.add("hidden");
  els.evaluationResults.classList.add("hidden");
  state.evalBundle = null;

  try {
    const res = await fetch(`/api/orders/${encodeURIComponent(cleaned)}`);
    const data = await res.json();

    if (!res.ok) {
      state.loadedOrder = null;
      state.seededRequest = null;
      els.orderStatusBadge.textContent = "Not Found";
      els.lookupError.textContent = data.error || `Order '${cleaned}' was not found.`;
      els.lookupError.classList.remove("hidden");
      els.orderInfoBody.innerHTML =
        '<div class="empty-placeholder">No verified order loaded. Check the Order ID and try again.</div>';
      return;
    }

    state.loadedOrder = data.order;
    state.seededRequest = data.seeded_request;
    if (data.clock_date) state.clockDate = data.clock_date;

    els.orderStatusBadge.textContent = data.order.order_status || "Verified";
    renderOrderCard(data.order);
    populateIntakeForm(data.seeded_request);
  } catch (err) {
    els.lookupError.textContent = `Lookup error: ${err.message}`;
    els.lookupError.classList.remove("hidden");
  }
}

function renderOrderCard(order) {
  const items = order.items || [];
  const productNames = items.map((i) => `${i.product_name} (x${i.quantity})`).join(", ");
  const categories = [...new Set(items.map((i) => i.category))].join(", ");
  const totalQty = items.reduce((acc, i) => acc + i.quantity, 0);
  const deliveryVal = order.delivery_date ? esc(order.delivery_date) : "Missing (NULL)";
  const deliveryClass = order.delivery_date ? "" : "val-null";
  const returnability = order.all_items_returnable
    ? "Returnable"
    : "Contains Non-Returnable Item";

  const itemRows = items
    .map(
      (i) => `
      <tr>
        <td>${esc(i.product_name)}</td>
        <td>${esc(i.category)}</td>
        <td>${esc(i.quantity)}</td>
        <td>$${Number(i.unit_price).toFixed(2)}</td>
        <td>${i.is_returnable ? "Yes" : "No"}</td>
      </tr>`
    )
    .join("");

  els.orderInfoBody.innerHTML = `
    <div class="kv-grid">
      <div class="kv-item"><div class="kv-key">Order ID</div><div class="kv-val">${esc(order.order_id)}</div></div>
      <div class="kv-item"><div class="kv-key">Customer Name</div><div class="kv-val">${esc(order.customer.customer_name)}</div></div>
      <div class="kv-item"><div class="kv-key">Purchase Date</div><div class="kv-val">${esc(order.purchase_date)}</div></div>
      <div class="kv-item"><div class="kv-key">Actual Delivery Date</div><div class="kv-val ${deliveryClass}">${deliveryVal}</div></div>
      <div class="kv-item"><div class="kv-key">Product(s)</div><div class="kv-val">${esc(productNames)}</div></div>
      <div class="kv-item"><div class="kv-key">Category</div><div class="kv-val">${esc(categories)}</div></div>
      <div class="kv-item"><div class="kv-key">Quantity</div><div class="kv-val">${esc(totalQty)}</div></div>
      <div class="kv-item"><div class="kv-key">Channel</div><div class="kv-val">${esc(order.purchase_channel)}</div></div>
      <div class="kv-item"><div class="kv-key">Region</div><div class="kv-val">${esc(order.region)}</div></div>
      <div class="kv-item"><div class="kv-key">Returnability</div><div class="kv-val">${esc(returnability)}</div></div>
    </div>
    <table class="items-mini-table">
      <thead>
        <tr>
          <th>Item</th>
          <th>Category</th>
          <th>Qty</th>
          <th>Unit Price</th>
          <th>Returnable</th>
        </tr>
      </thead>
      <tbody>${itemRows}</tbody>
    </table>
  `;
}

function populateIntakeForm(seeded) {
  if (seeded) {
    els.customerMessage.value = seeded.customer_message || "";
    const cond = seeded.product_condition || "missing";
    els.productCondition.value = [...els.productCondition.options].some((o) => o.value === cond)
      ? cond
      : "unopened";
    els.requestDateInput.value = seeded.request_date || state.clockDate;
    els.proofAvailable.checked = seeded.purchase_proof_available !== false;
    els.packagingAvailable.checked = seeded.packaging_available !== false;
  } else {
    els.customerMessage.value = "Hello, I would like to return this item for a refund.";
    els.productCondition.value = "unopened";
    els.requestDateInput.value = state.clockDate;
    els.proofAvailable.checked = true;
    els.packagingAvailable.checked = true;
  }
}

async function runEvaluation(endpoint = "/api/evaluate") {
  if (!state.loadedOrder) {
    showToast("Please search and load a valid Order ID first.", "error");
    return;
  }
  const message = els.customerMessage.value.trim();
  if (!message) {
    showToast("Please enter the customer message.", "error");
    return;
  }

  setLoading(true);
  els.saveReviewAlert.classList.add("hidden");

  const payload = {
    order_id: state.loadedOrder.order_id,
    customer_message: message,
    request_date: els.requestDateInput.value || state.clockDate,
    product_condition: els.productCondition.value,
    purchase_proof_available: els.proofAvailable.checked,
    packaging_available: els.packagingAvailable.checked,
    request_id:
      state.evalBundle?.request?.request_id ||
      (state.seededRequest && state.seededRequest.customer_message === message
        ? state.seededRequest.request_id
        : null),
  };

  try {
    const res = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.error || "Evaluation failed.", "error");
      return;
    }

    state.evalBundle = data;
    renderEvaluationBundle(data, endpoint === "/api/evaluate");
    showToast(
      endpoint === "/api/regenerate"
        ? "Customer reply regenerated."
        : `Evaluation complete: ${data.rule_result.decision}`,
      "success"
    );
  } catch (err) {
    showToast(`Request failed: ${err.message}`, "error");
  } finally {
    setLoading(false);
  }
}

function renderEvaluationBundle(bundle, shouldScroll = true) {
  els.evaluationResults.classList.remove("hidden");

  const rule = bundle.rule_result;
  const policy = bundle.policy;
  const clauses = bundle.clauses || [];
  const llm = bundle.llm_output;
  const req = bundle.request;

  // Rule Evaluation Banner & 6-Metric Strip
  els.decisionBadge.textContent = rule.decision;
  els.decisionBadge.className = `decision-badge decision-${rule.decision}`;
  els.ruleReasonText.textContent = rule.reason;

  const daysVal =
    rule.days_since_delivery !== null && rule.days_since_delivery !== undefined
      ? `${rule.days_since_delivery} day(s)`
      : "N/A (Missing)";
  const windowVal =
    rule.allowed_return_days !== null && rule.allowed_return_days !== undefined
      ? `${rule.allowed_return_days} days`
      : "N/A";

  els.ruleMetricsGrid.innerHTML = `
    <div class="kv-item"><div class="kv-key">Actual Delivery Date</div><div class="kv-val">${esc(rule.delivery_date || "Missing (NULL)")}</div></div>
    <div class="kv-item"><div class="kv-key">Request Date</div><div class="kv-val">${esc(req.request_date)}</div></div>
    <div class="kv-item"><div class="kv-key">Days Since Delivery</div><div class="kv-val">${esc(daysVal)}</div></div>
    <div class="kv-item"><div class="kv-key">Allowed Window</div><div class="kv-val">${esc(windowVal)}</div></div>
    <div class="kv-item"><div class="kv-key">Product Exception</div><div class="kv-val">${rule.product_exception ? "Yes (Restricted)" : "None"}</div></div>
    <div class="kv-item"><div class="kv-key">Evidence Status</div><div class="kv-val">${esc(rule.evidence_status)}</div></div>
  `;

  els.ruleChecksList.innerHTML = (rule.rule_checks || [])
    .map(
      (chk) => `
      <div class="rule-row">
        <div><strong>${esc(chk.rule_name)}:</strong> ${esc(chk.detail)}</div>
        <span class="rule-tag rule-${esc(chk.status)}">${esc(chk.status)}</span>
      </div>`
    )
    .join("");

  // Policy Evidence
  if (!policy) {
    els.policyVersionTag.textContent = "No Matching Policy";
    els.policyMetaGrid.innerHTML = `
      <div class="kv-item" style="grid-column: 1 / -1;">
        <div class="kv-key">Policy Scope</div>
        <div class="kv-val val-null">No active policy covers this order's purchase date, region, and channel. Routed to MANUAL_REVIEW.</div>
      </div>`;
    els.clausesContainer.innerHTML = "";
  } else {
    els.policyVersionTag.textContent = `v${policy.version}`;
    const eff = `${policy.effective_from} to ${policy.effective_until || "Present"}`;
    els.policyMetaGrid.innerHTML = `
      <div class="kv-item"><div class="kv-key">Policy ID &amp; Version</div><div class="kv-val">${esc(policy.policy_id)} (v${esc(policy.version)})</div></div>
      <div class="kv-item"><div class="kv-key">Effective Dates</div><div class="kv-val">${esc(eff)}</div></div>
      <div class="kv-item"><div class="kv-key">Region / Channel</div><div class="kv-val">${esc(policy.region)} / ${esc(policy.purchase_channel)}</div></div>
      <div class="kv-item"><div class="kv-key">Return Window</div><div class="kv-val">${esc(policy.allowed_return_days)} calendar days</div></div>
    `;
    els.clausesContainer.innerHTML = clauses.length
      ? clauses
          .map(
            (c) => `
          <div class="clause-box">
            <div class="clause-meta">${esc(c.clause_id)} &bull; ${esc(c.source_document)} &bull; Policy v${esc(c.policy_version)} (${esc(c.region)} / ${esc(c.purchase_channel)})</div>
            <div class="clause-text">${esc(c.text)}</div>
          </div>`
          )
          .join("")
      : '<p class="alert alert-warn">No matching clauses retrieved; routed to MANUAL_REVIEW.</p>';
  }

  // AI Response
  if (llm.is_offline_template) {
    els.llmModeBadge.textContent = "Offline Template Safeguard";
    els.offlineWarning.textContent =
      "Offline deterministic template used (" +
      (llm.validation_notes || []).join("; ") +
      ").";
    els.offlineWarning.classList.remove("hidden");
  } else {
    els.llmModeBadge.textContent = "Validated Draft";
    els.offlineWarning.classList.add("hidden");
  }

  els.aiExplanation.textContent = llm.explanation;
  els.policyRefsRow.innerHTML = (llm.policy_references || [])
    .map((r) => `<span class="ref-tag">${esc(r)}</span>`)
    .join("");
  els.customerReplyEditor.value = llm.customer_reply;

  // Reset Reviewer Decision UI
  document.querySelector('input[name="reviewAction"][value="approve"]').checked = true;
  els.overrideFields.classList.add("hidden");
  els.overrideReasonInput.value = "";
  els.overrideDecisionSelect.value = rule.decision;

  if (shouldScroll) {
    els.evaluationResults.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

async function saveReview() {
  if (!state.evalBundle) return;

  const reviewer = els.reviewerName.value.trim();
  if (!reviewer) {
    showSaveAlert("Reviewer Name / ID is required.", "error");
    return;
  }

  const action = document.querySelector('input[name="reviewAction"]:checked').value;
  const aiRec = state.evalBundle.rule_result.decision;
  let finalDecision = aiRec;
  let overrideReason = null;

  if (action === "override") {
    finalDecision = els.overrideDecisionSelect.value;
    overrideReason = els.overrideReasonInput.value.trim();
    if (finalDecision === aiRec) {
      showSaveAlert("Select a different Final Decision when overriding, or choose Approve.", "error");
      return;
    }
    if (!overrideReason) {
      showSaveAlert("Mandatory override reason is required when overriding.", "error");
      return;
    }
  }

  const payload = {
    request_id: state.evalBundle.request.request_id,
    ai_recommendation: aiRec,
    rule_reason: state.evalBundle.rule_result.reason,
    final_reviewer_decision: finalDecision,
    reviewer_name: reviewer,
    override_reason: overrideReason,
    generated_response: state.evalBundle.llm_output.customer_reply,
    edited_response: els.customerReplyEditor.value,
  };

  try {
    const res = await fetch("/api/reviews", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      showSaveAlert(data.error || "Failed to save review record.", "error");
      return;
    }
    showSaveAlert(
      `Saved ${data.review.review_id} for ${data.review.order_id} (${data.review.final_reviewer_decision} — ${data.review.review_status}).`,
      "success"
    );
    showToast("Review decision saved.", "success");
    await loadReviewHistory();
  } catch (err) {
    showSaveAlert(`Error saving review: ${err.message}`, "error");
  }
}

function showSaveAlert(msg, type) {
  els.saveReviewAlert.textContent = msg;
  els.saveReviewAlert.className = `alert alert-${type}`;
  els.saveReviewAlert.classList.remove("hidden");
}

async function loadReviewHistory() {
  const decision = els.historyDecisionFilter.value || "ALL";
  const orderFilter = els.historyOrderFilter.value.trim();
  const params = new URLSearchParams({ decision, order_id: orderFilter });

  try {
    const res = await fetch(`/api/reviews?${params.toString()}`);
    const data = await res.json();
    const reviews = data.reviews || [];
    if (!reviews.length) {
      els.historyTableBody.innerHTML =
        '<tr><td colspan="8" class="empty-cell">No review records match the current filters.</td></tr>';
      return;
    }
    els.historyTableBody.innerHTML = reviews
      .map(
        (r) => `
        <tr>
          <td><strong>${esc(r.order_id)}</strong></td>
          <td><code>${esc(r.request_id)}</code></td>
          <td><span class="decision-badge decision-${esc(r.ai_recommendation)}">${esc(r.ai_recommendation)}</span></td>
          <td><span class="decision-badge decision-${esc(r.final_reviewer_decision)}">${esc(r.final_reviewer_decision)}</span></td>
          <td>${esc(r.reviewer_name)}</td>
          <td>${esc(r.reviewed_at)}</td>
          <td>${r.review_status === "overridden" ? "Overridden" : "Approved"}</td>
          <td>${esc(r.override_reason || "-")}</td>
        </tr>`
      )
      .join("");
  } catch (err) {
    console.error("Failed to load review history:", err);
  }
}

// Event bindings
els.searchOrderBtn.addEventListener("click", () => lookupOrder(els.orderIdInput.value));
els.orderIdInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    lookupOrder(els.orderIdInput.value);
  }
});
els.orderSelect.addEventListener("change", () => {
  if (els.orderSelect.value) lookupOrder(els.orderSelect.value);
});
els.evaluateForm.addEventListener("submit", (e) => {
  e.preventDefault();
  runEvaluation("/api/evaluate");
});
els.regenerateBtn.addEventListener("click", () => runEvaluation("/api/regenerate"));
els.copyReplyBtn.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(els.customerReplyEditor.value);
    showToast("Customer reply copied to clipboard.", "success");
  } catch {
    showToast("Clipboard permission unavailable.", "error");
  }
});
document.querySelectorAll('input[name="reviewAction"]').forEach((radio) => {
  radio.addEventListener("change", () => {
    const isOverride = radio.value === "override" && radio.checked;
    els.overrideFields.classList.toggle("hidden", !isOverride);
  });
});
els.saveReviewBtn.addEventListener("click", saveReview);
els.refreshHistoryBtn.addEventListener("click", loadReviewHistory);
els.historyDecisionFilter.addEventListener("change", loadReviewHistory);
els.historyOrderFilter.addEventListener("input", loadReviewHistory);

// Initial boot
document.addEventListener("DOMContentLoaded", async () => {
  await loadOrdersList();
  await lookupOrder("ORD-1001");
  await loadReviewHistory();
});
