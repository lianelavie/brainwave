// ── Auth check on every page ──────────────────────────────────
fetch('/auth/me', { credentials: 'include' })
    .then(r => {
        if (!r.ok) window.location.href = '/login.html';
        return r.json();
    })
    .then(data => {
        // Set user name in nav if element exists
        const nameEl = document.getElementById('nav-user-name');
        if (nameEl) nameEl.textContent = data.name;
    })
    .catch(() => window.location.href = '/login.html');

// ── Logout ────────────────────────────────────────────────────
function logout() {
    fetch('/auth/logout', { method: 'POST', credentials: 'include' })
        .then(() => window.location.href = '/login.html');
}

// ── Scroll reveal tiles ───────────────────────────────────────
window.addEventListener('scroll', function () {
    const header = document.querySelector('header');
    const tiles  = document.querySelector('.tiles');
    if (!header || !tiles) return;
    if (window.scrollY > header.offsetHeight * 0.6) {
        tiles.classList.add('visible');
    }
});

function scrollToTiles() {
    const tiles = document.querySelector('.tiles');
    if (tiles) {
        tiles.scrollIntoView({ behavior: 'smooth' });
        setTimeout(() => tiles.classList.add('visible'), 400);
    }
}

// ── Navigation (homepage inline sections) ─────────────────────
function showFeature(feature) {
    document.getElementById('main-header').classList.add('hidden');
    document.getElementById('tiles').classList.add('hidden');
    const nav = document.getElementById('main-nav');
    if (nav) nav.style.display = 'flex';
    document.querySelectorAll('.feature-section').forEach(s => s.classList.add('hidden'));
    const section = document.getElementById(feature + '-section');
    if (section) {
        section.classList.remove('hidden');
        window.scrollTo({ top: 0, behavior: 'smooth' });
    }
}

function showHome() {
    document.getElementById('main-header').classList.remove('hidden');
    document.getElementById('tiles').classList.remove('hidden');
    const nav = document.getElementById('main-nav');
    if (nav) nav.style.display = 'none';
    document.querySelectorAll('.feature-section').forEach(s => s.classList.add('hidden'));
    window.scrollTo({ top: 0, behavior: 'smooth' });
}

// ── Output helpers ────────────────────────────────────────────
function showLoading(outputId, btn, msg) {
    if (btn) { btn.disabled = true; btn._orig = btn.textContent; btn.textContent = 'Processing…'; }
    const box = document.getElementById(outputId);
    if (box) {
        box.style.display = 'block';
        box.innerHTML = `<div class="loading"><div class="spinner"></div><p>${msg}</p></div>`;
    }
}

function hideLoading(btn) {
    if (btn) { btn.disabled = false; btn.textContent = btn._orig || btn.textContent; }
}

function showError(outputId, msg) {
    const box = document.getElementById(outputId);
    if (box) box.innerHTML = `
        <div class="out-header"><span class="out-label">⚠️ Error</span></div>
        <div class="out-body"><p style="color:var(--wrong)">${escHtml(msg)}</p></div>`;
}

// ── Summarize form ────────────────────────────────────────────
const summarizeForm = document.getElementById('summarize-form');
if (summarizeForm) {
    summarizeForm.addEventListener('submit', async function (e) {
        e.preventDefault();
        const file = document.getElementById('summarize-file').files[0];
        const btn  = summarizeForm.querySelector('button[type="submit"]');
        if (!file) { alert('Please select a PDF file.'); return; }

        showLoading('summarize-output', btn, 'Summarizing your notes with AI…');
        const formData = new FormData();
        formData.append('file', file);

        try {
            const res    = await fetch('/summarize', { method: 'POST', body: formData, credentials: 'include' });
            const result = await res.json();
            hideLoading(btn);
            if (res.status === 401) { window.location.href = '/login.html'; return; }

            const box = document.getElementById('summarize-output');
            if (result.error) {
                showError('summarize-output', result.error);
            } else {
                box.style.display = 'block';
                box.innerHTML = `
                    <div class="out-header">
                        <span class="out-label">✅ Summary</span>
                        <span style="font-size:0.75rem;color:var(--muted)">${escHtml(file.name)}</span>
                    </div>
                    <div class="out-body"><p>${escHtml(result.summary)}</p></div>`;
            }
        } catch (err) {
            hideLoading(btn);
            showError('summarize-output', 'Could not connect to server.');
        }
    });
}

// ── MCQ form ──────────────────────────────────────────────────
const mcqForm = document.getElementById('mcq-form');
if (mcqForm) {
    mcqForm.addEventListener('submit', async function (e) {
        e.preventDefault();
        const file = document.getElementById('mcq-file').files[0];
        const btn  = mcqForm.querySelector('button[type="submit"]');
        if (!file) { alert('Please select a PDF file.'); return; }

        showLoading('mcq-output', btn, 'Generating MCQs from your PDF…');
        const formData = new FormData();
        formData.append('file', file);

        try {
            const res    = await fetch('/generate-mcq', { method: 'POST', body: formData, credentials: 'include' });
            const result = await res.json();
            hideLoading(btn);
            if (res.status === 401) { window.location.href = '/login.html'; return; }

            const box = document.getElementById('mcq-output');
            if (result.error) {
                showError('mcq-output', result.error);
            } else {
                box.style.display = 'block';
                box.innerHTML = `
                    <div class="out-header">
                        <span class="out-label">✅ ${result.mcqs.length} MCQs Generated</span>
                        <span style="font-size:0.75rem;color:var(--muted)">${escHtml(file.name)}</span>
                    </div>
                    <div class="out-body">
                        ${renderMCQCards(result.mcqs)}
                        <div class="score-pill" id="score-display" style="display:none">
                            Score: <strong id="score-val">0</strong> / ${result.mcqs.length}
                        </div>
                    </div>`;
                attachMCQListeners(box, result.mcqs, result.id, file.name);
            }
        } catch (err) {
            hideLoading(btn);
            showError('mcq-output', 'Could not connect to server.');
        }
    });
}

// ── MCQ rendering ─────────────────────────────────────────────
function renderMCQCards(mcqs) {
    return mcqs.map((q, qi) => `
        <div class="mcq-card" id="mcq-${qi}" data-correct="${escAttr(q.correct_answer)}">
            <p class="mcq-q">Q${qi + 1}. ${escHtml(q.question)}</p>
            <div class="mcq-opts">
                ${q.options.map((opt, oi) => `
                    <button class="mcq-opt" data-val="${escAttr(opt)}">
                        <span class="opt-letter">${String.fromCharCode(65 + oi)}</span>
                        <span>${escHtml(opt)}</span>
                    </button>`).join('')}
            </div>
        </div>`).join('');
}

function attachMCQListeners(container, mcqs, mcqId, filename) {
    let answered     = 0;
    let correctScore = 0;   // FIX: counts only questions answered correctly
    const total      = mcqs.length;

    container.querySelectorAll('.mcq-opt').forEach(btn => {
        btn.addEventListener('click', function () {
            const card    = this.closest('.mcq-card');
            if (card.dataset.answered) return;
            card.dataset.answered = '1';
            answered++;

            const correct = card.dataset.correct;
            const chosen  = this.dataset.val;

            card.querySelectorAll('.mcq-opt').forEach(b => {
                b.classList.add('revealed');
                b.style.cursor = 'default';
                if (b.dataset.val === correct) b.classList.add('correct');
            });

            // FIX: only add to the score when the chosen option is right
            if (chosen === correct) {
                correctScore++;
            } else {
                this.classList.add('wrong');
            }

            // update score display
            const scoreDisplay = document.getElementById('score-display');
            if (scoreDisplay) {
                scoreDisplay.style.display = 'inline-block';
                const correctCount = correctScore;   // FIX: was counting every revealed .correct button
                document.getElementById('score-val').textContent = correctCount;

                // save score when all answered
                if (answered === total) {
                    fetch('/scores', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        credentials: 'include',
                        body: JSON.stringify({
                            mcq_id:   mcqId,
                            filename: filename,
                            score:    correctCount,
                            total:    total
                        })
                    }).catch(() => {});
                }
            }
        });
    });
}

// ── Utilities ─────────────────────────────────────────────────
function escHtml(s) {
    return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
function escAttr(s) {
    return String(s ?? '').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}
