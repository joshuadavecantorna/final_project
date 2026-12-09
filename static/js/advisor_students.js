/* Advisor student tracker: async search + risk/program filtering (no reload). */
(function () {
  "use strict";

  const root = document.getElementById("advisorStudents");
  if (!root) return;
  const apiUrl = root.dataset.apiUrl;
  const logsUrl = root.dataset.logsUrl;

  const tbody = document.getElementById("studentsTableBody");
  const search = document.getElementById("studentSearch");
  const riskFilter = document.getElementById("riskFilter");
  const programFilter = document.getElementById("programFilter");
  const resetBtn = document.getElementById("resetFilters");
  const countEl = document.getElementById("studentCount");
  let programsLoaded = false;

  const RISK = ["low", "medium", "high"];

  function esc(value) {
    return OJT.escapeHtml(value);
  }

  function renderRows(students) {
    if (!tbody) return;
    if (!students.length) {
      tbody.innerHTML =
        '<tr><td colspan="8" class="empty-state">No students match the current filters.</td></tr>';
      return;
    }
    const html = students
      .map(function (s) {
        const risk = RISK.includes(s.risk) ? s.risk : "low";
        const percent = Math.max(0, Math.min(100, Number(s.percent) || 0));
        const barClass =
          risk === "high" ? "bg-danger" : risk === "medium" ? "bg-warning" : "bg-success";
        return (
          "<tr>" +
          '<td class="text-nowrap"><div class="fw-semibold">' + esc(s.name) + "</div>" +
          '<div class="small text-secondary mono">' + esc(s.student_number) + "</div></td>" +
          '<td class="small">' + esc(s.program) + "</td>" +
          '<td class="small text-truncate-cell">' + esc(s.company) + "</td>" +
          '<td><div class="progress progress-thin mb-1" style="width:120px;">' +
          '<div class="progress-bar ' + barClass + '" style="width:' + percent.toFixed(1) + '%"></div></div>' +
          '<span class="small text-secondary">' + percent.toFixed(1) + "%</span></td>" +
          '<td class="small text-nowrap"><strong>' + OJT.formatNumber(s.approved_hours, 1) + "h</strong> / " +
          esc(s.required_hours) + "h</td>" +
          '<td class="small"><span class="badge text-bg-light border">' + esc(s.pending_logs) + "</span></td>" +
          "<td>" + OJT.riskBadge(risk, s.risk_label) + "</td>" +
          '<td class="text-end text-nowrap">' +
          '<a class="btn btn-sm btn-outline-primary" href="' +
          esc(logsUrl) + "?student=" + encodeURIComponent(s.student_number) + '">Logs</a> ' +
          '<a class="btn btn-sm btn-outline-success" href="/advisor/reports/' +
          esc(s.id) + '/csv/">CSV</a> ' +
          '<a class="btn btn-sm btn-outline-danger" href="/advisor/reports/' +
          esc(s.id) + '/pdf/">PDF</a>' +
          "</td>" +
          "</tr>"
        );
      })
      .join("");
    tbody.innerHTML = html;
  }

  function fillPrograms(programs) {
    if (!programFilter || programsLoaded || !programs || !programs.length) return;
    programs.forEach(function (program) {
      const option = document.createElement("option");
      option.value = program;
      option.textContent = program;
      programFilter.appendChild(option);
    });
    programsLoaded = true;
  }

  let requestSeq = 0;

  async function refresh() {
    const params = new URLSearchParams();
    if (search && search.value.trim()) params.set("q", search.value.trim());
    if (riskFilter && riskFilter.value) params.set("risk", riskFilter.value);
    if (programFilter && programFilter.value) params.set("program", programFilter.value);
    const url = apiUrl + (params.toString() ? "?" + params.toString() : "");
    const seq = ++requestSeq;

    try {
      if (tbody) tbody.style.opacity = "0.5";
      const data = await OJT.fetchJSON(url);
      if (seq !== requestSeq) return; // ignore stale responses
      fillPrograms(data.programs);
      renderRows(data.students);
      if (countEl) countEl.textContent = data.count;
    } catch (error) {
      if (seq !== requestSeq) return;
      OJT.toast("Could not load students: " + OJT.errorMessage(error), "danger");
      if (tbody) {
        tbody.innerHTML =
          '<tr><td colspan="8" class="empty-state">Failed to load students.</td></tr>';
      }
    } finally {
      if (seq === requestSeq && tbody) tbody.style.opacity = "1";
    }
  }

  if (search) search.addEventListener("input", OJT.debounce(refresh, 300));
  if (riskFilter) riskFilter.addEventListener("change", refresh);
  if (programFilter) programFilter.addEventListener("change", refresh);
  if (resetBtn) {
    resetBtn.addEventListener("click", function () {
      if (search) search.value = "";
      if (riskFilter) riskFilter.value = "";
      if (programFilter) programFilter.value = "";
      refresh();
    });
  }

  refresh();
})();
