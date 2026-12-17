// const API_BASE = window.location.port === "8000" ? "" : "http://127.0.0.1:8000";
const API_BASE = "";

const chatHistory = [];
let allDocsCatalog = [];
let currentViewerDocId = null;
let currentPdfDoc = null;
let selectedSnippet = "";

if (window.pdfjsLib) {
    pdfjsLib.GlobalWorkerOptions.workerSrc =
        "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";
}

const workspace = document.getElementById("workspace");
const toggleViewerBtn = document.getElementById("toggleViewerBtn");
const statusText = document.getElementById("statusText");
const uploadZone = document.getElementById("uploadZone");
const uploadCtaBtn = document.getElementById("uploadCtaBtn");
const uploadHint = document.getElementById("uploadHint");
const uploadProgress = document.getElementById("uploadProgress");
const fileInput = document.getElementById("fileInput");
const refreshBtn = document.getElementById("refreshBtn");
const docList = document.getElementById("docList");

const viewerPanel = document.getElementById("viewerPanel");
const viewerTitle = document.getElementById("viewerTitle");
const viewerPlaceholder = document.getElementById("viewerPlaceholder");
const pdfScrollContainer = document.getElementById("pdfScrollContainer");
const docTextViewer = document.getElementById("docTextViewer");
const pageIndicator = document.getElementById("pageIndicator");
const jumpPageInput = document.getElementById("jumpPageInput");
const jumpPageBtn = document.getElementById("jumpPageBtn");
const openExternalLink = document.getElementById("openExternalLink");
const deleteCurrentDocBtn = document.getElementById("deleteCurrentDocBtn");
const selectionPopover = document.getElementById("selectionPopover");

const messages = document.getElementById("messages");
const chatForm = document.getElementById("chatForm");
const chatInput = document.getElementById("chatInput");
const sendBtn = document.getElementById("sendBtn");
const clearChatBtn = document.getElementById("clearChatBtn");

const scopeDocSelect = document.getElementById("scopeDocSelect");
const scopeSecSelect = document.getElementById("scopeSecSelect");
const scopePageInput = document.getElementById("scopePageInput");
const resetScopeBtn = document.getElementById("resetScopeBtn");

const selectedQuoteBar = document.getElementById("selectedQuoteBar");
const selectedQuotePreview = document.getElementById("selectedQuotePreview");
const clearQuoteBtn = document.getElementById("clearQuoteBtn");

if (toggleViewerBtn && workspace) {
    toggleViewerBtn.addEventListener("click", () => {
        const hidden = workspace.classList.toggle("viewer-hidden");
        toggleViewerBtn.textContent = hidden ? "Show Doc Viewer" : "Hide Doc Viewer";
    });
}

if (deleteCurrentDocBtn) {
    deleteCurrentDocBtn.addEventListener("click", async () => {
        if (!currentViewerDocId) return;
        if (!confirm(`Delete "${currentViewerDocId}"?`)) return;
        await deleteDocument(currentViewerDocId);
    });
}

function setSelectedSnippet(text) {
    selectedSnippet = (text || "").trim();
    if (!selectedQuoteBar || !selectedQuotePreview) return;

    if (selectedSnippet) {
        selectedQuotePreview.textContent = `"${selectedSnippet}"`;
        selectedQuoteBar.style.display = "flex";
    } else {
        selectedQuotePreview.textContent = "";
        selectedQuoteBar.style.display = "none";
    }
}

if (clearQuoteBtn) {
    clearQuoteBtn.addEventListener("click", () => setSelectedSnippet(""));
}

if (viewerPanel) {
    viewerPanel.addEventListener("mouseup", (e) => {
        const sel = window.getSelection();
        const text = sel ? sel.toString().trim() : "";
        if (text.length > 2) {
            setSelectedSnippet(text);
            if (selectionPopover) {
                selectionPopover.style.left = `${Math.min(e.clientX, window.innerWidth - 180)}px`;
                selectionPopover.style.top = `${Math.max(e.clientY - 38, 12)}px`;
                selectionPopover.style.display = "block";
            }
        } else if (selectionPopover) {
            selectionPopover.style.display = "none";
        }
    });
}

if (selectionPopover) {
    selectionPopover.addEventListener("click", () => {
        selectionPopover.style.display = "none";
        if (chatInput) chatInput.focus();
    });

    document.addEventListener("mousedown", (e) => {
        if (e.target !== selectionPopover) {
            selectionPopover.style.display = "none";
        }
    });
}

function populateScopeSections(docId, selectedSecId = "") {
    if (!scopeSecSelect) return;
    scopeSecSelect.innerHTML = `<option value="">All Sections</option>`;
    const doc = allDocsCatalog.find((d) => d.doc_id === docId);
    if (!doc) {
        scopeSecSelect.disabled = true;
        return;
    }
    scopeSecSelect.disabled = false;
    (doc.outline || []).forEach((sec) => {
        const opt = document.createElement("option");
        opt.value = sec.section_id;
        const pageTag = sec.pages && sec.pages.length ? ` (p.${sec.pages[0]})` : "";
        opt.textContent = `${sec.title}${pageTag}`;
        scopeSecSelect.appendChild(opt);
    });
    if (selectedSecId) scopeSecSelect.value = selectedSecId;
}

function setChatScope(docId = "", secId = "", page = "") {
    if (scopeDocSelect) scopeDocSelect.value = docId;
    populateScopeSections(docId, secId);
    if (scopePageInput) scopePageInput.value = page || "";
}

if (scopeDocSelect) {
    scopeDocSelect.addEventListener("change", () => {
        const docId = scopeDocSelect.value;
        populateScopeSections(docId);
        if (scopePageInput) scopePageInput.value = "";
        setSelectedSnippet("");
        if (docId) openDocumentInViewer(docId, null, 1);
    });
}

if (scopeSecSelect) {
    scopeSecSelect.addEventListener("change", () => {
        const docId = scopeDocSelect.value;
        const secId = scopeSecSelect.value;
        if (docId && secId) openDocumentInViewer(docId, secId);
    });
}

if (scopePageInput) {
    scopePageInput.addEventListener("change", () => {
        const page = parseInt(scopePageInput.value, 10);
        if (scopeDocSelect && scopeDocSelect.value && page > 0) {
            scrollToPdfPage(page);
        }
    });
}

if (resetScopeBtn) {
    resetScopeBtn.addEventListener("click", () => {
        setChatScope("", "", "");
        setSelectedSnippet("");
        document.querySelectorAll(".sec-item.active").forEach((el) => el.classList.remove("active"));
    });
}

if (jumpPageBtn) {
    jumpPageBtn.addEventListener("click", () => {
        const page = parseInt(jumpPageInput.value, 10);
        if (currentViewerDocId && page > 0) {
            if (scopePageInput) scopePageInput.value = page;
            scrollToPdfPage(page);
        }
    });
}

function scrollToPdfPage(pageNum) {
    if (!pdfScrollContainer) return;
    const targetWrapper = pdfScrollContainer.querySelector(`[data-page-number="${pageNum}"]`);
    if (targetWrapper) {
        targetWrapper.scrollIntoView({ behavior: "smooth", block: "start" });
        if (scopePageInput) scopePageInput.value = pageNum;
        if (jumpPageInput) jumpPageInput.value = pageNum;
        if (currentPdfDoc && pageIndicator) {
            pageIndicator.textContent = `Page ${pageNum} / ${currentPdfDoc.numPages}`;
        }
    }
}

if (pdfScrollContainer) {
    pdfScrollContainer.addEventListener("scroll", () => {
        if (!currentPdfDoc) return;
        const wrappers = pdfScrollContainer.querySelectorAll(".pdf-page-wrapper");
        const containerTop = pdfScrollContainer.getBoundingClientRect().top;

        let closestPage = 1;
        let minOffset = Infinity;

        wrappers.forEach((w) => {
            const offset = Math.abs(w.getBoundingClientRect().top - containerTop - 20);
            if (offset < minOffset) {
                minOffset = offset;
                closestPage = parseInt(w.dataset.pageNumber, 10);
            }
        });

        if (pageIndicator) pageIndicator.textContent = `Page ${closestPage} / ${currentPdfDoc.numPages}`;
        if (jumpPageInput) jumpPageInput.value = closestPage;
        if (scopeDocSelect && scopePageInput && scopeDocSelect.value === currentViewerDocId) {
            scopePageInput.value = closestPage;
        }
    });
}

async function renderSelectablePdf(fileUrl, targetPage = 1) {
    if (!pdfScrollContainer) return;
    pdfScrollContainer.innerHTML = `<p style="color:#9ca3af;font-size:0.85rem;">Loading PDF pages...</p>`;

    if (!window.pdfjsLib) {
        pdfScrollContainer.innerHTML = `<p style="color:#f87171;font-size:0.85rem;">PDF.js failed to load. Check internet access or open the PDF in a new tab.</p>`;
        return;
    }

    const loadingTask = pdfjsLib.getDocument(fileUrl);
    currentPdfDoc = await loadingTask.promise;

    pdfScrollContainer.innerHTML = "";
    if (pageIndicator) {
        pageIndicator.style.display = "inline";
        pageIndicator.textContent = `Page ${targetPage} / ${currentPdfDoc.numPages}`;
    }

    const scale = 1.25;

    for (let pageNum = 1; pageNum <= currentPdfDoc.numPages; pageNum++) {
        const page = await currentPdfDoc.getPage(pageNum);
        const viewport = page.getViewport({ scale });

        const wrapper = document.createElement("div");
        wrapper.className = "pdf-page-wrapper";
        wrapper.dataset.pageNumber = pageNum;
        wrapper.style.width = `${viewport.width}px`;
        wrapper.style.height = `${viewport.height}px`;

        const badge = document.createElement("span");
        badge.className = "pdf-page-badge";
        badge.textContent = `Page ${pageNum}`;
        wrapper.appendChild(badge);

        const canvas = document.createElement("canvas");
        canvas.width = viewport.width;
        canvas.height = viewport.height;
        wrapper.appendChild(canvas);

        const textLayerDiv = document.createElement("div");
        textLayerDiv.className = "textLayer";
        textLayerDiv.style.width = `${viewport.width}px`;
        textLayerDiv.style.height = `${viewport.height}px`;
        wrapper.appendChild(textLayerDiv);

        pdfScrollContainer.appendChild(wrapper);

        const ctx = canvas.getContext("2d");
        await page.render({ canvasContext: ctx, viewport }).promise;

        const textContent = await page.getTextContent();
        pdfjsLib.renderTextLayer({
            textContentSource: textContent,
            container: textLayerDiv,
            viewport,
            textDivs: [],
        });
    }

    if (targetPage > 1) {
        scrollToPdfPage(targetPage);
    }
}

async function loadDocuments() {
    try {
        const res = await fetch(`${API_BASE}/documents`);
        const docs = await res.json();
        allDocsCatalog = docs;
        if (statusText) {
            statusText.textContent = `${docs.length} document${docs.length === 1 ? "" : "s"} indexed`;
        }

        if (scopeDocSelect) {
            const prevDoc = scopeDocSelect.value;
            scopeDocSelect.innerHTML = `<option value="">All Documents</option>`;
            docs.forEach((d) => {
                const opt = document.createElement("option");
                opt.value = d.doc_id;
                opt.textContent = d.doc_id;
                scopeDocSelect.appendChild(opt);
            });
            if (prevDoc && docs.some((d) => d.doc_id === prevDoc)) {
                scopeDocSelect.value = prevDoc;
                populateScopeSections(prevDoc, scopeSecSelect ? scopeSecSelect.value : "");
            } else {
                populateScopeSections("");
            }
        }

        if (!docList) return;

        if (!docs.length) {
            docList.innerHTML = `<p style="color:#9ca3af;font-size:0.83rem;padding:8px;">No files yet. Upload a PDF, DOCX, or TXT above.</p>`;
            return;
        }

        docList.innerHTML = "";
        docs.forEach((doc) => {
            const card = document.createElement("div");
            card.className = "doc-card";

            const head = document.createElement("div");
            head.className = "doc-card-head";

            const docName = document.createElement("span");
            docName.className = "doc-name";
            docName.title = doc.doc_id;
            docName.textContent = doc.doc_id;

            const actionsWrap = document.createElement("div");
            actionsWrap.className = "doc-head-actions";

            const docCount = document.createElement("span");
            docCount.className = "doc-count";
            docCount.textContent = `${doc.total_sections} sec`;

            const delBtn = document.createElement("button");
            delBtn.type = "button";
            delBtn.className = "delete-doc-btn";
            delBtn.title = `Delete ${doc.doc_id}`;
            delBtn.textContent = "Delete";
            delBtn.addEventListener("click", async (e) => {
                e.stopPropagation();
                if (!confirm(`Delete "${doc.doc_id}"?`)) return;
                await deleteDocument(doc.doc_id);
            });

            actionsWrap.appendChild(docCount);
            actionsWrap.appendChild(delBtn);

            head.appendChild(docName);
            head.appendChild(actionsWrap);

            const secList = document.createElement("div");
            secList.className = "sec-list";

            head.addEventListener("click", () => {
                secList.style.display = secList.style.display === "none" ? "block" : "none";
                setChatScope(doc.doc_id, "", 1);
                openDocumentInViewer(doc.doc_id, null, 1);
            });

            (doc.outline || []).forEach((sec) => {
                const row = document.createElement("div");
                row.className = "sec-item";
                row.addEventListener("click", () => {
                    document.querySelectorAll(".sec-item.active").forEach((el) => el.classList.remove("active"));
                    row.classList.add("active");
                    const startPage = sec.pages && sec.pages.length ? sec.pages[0] : 1;
                    setChatScope(doc.doc_id, sec.section_id, startPage);
                    openDocumentInViewer(doc.doc_id, sec.section_id, startPage);
                });

                const secTitle = document.createElement("span");
                secTitle.className = "sec-title";
                secTitle.title = sec.title;
                secTitle.textContent = sec.title;

                const secBadge = document.createElement("span");
                secBadge.className = "sec-badge";
                secBadge.textContent =
                    sec.pages && sec.pages.length
                        ? sec.pages.length > 1
                            ? `p.${sec.pages[0]}-${sec.pages[sec.pages.length - 1]}`
                            : `p.${sec.pages[0]}`
                        : sec.section_id;

                row.appendChild(secTitle);
                row.appendChild(secBadge);
                secList.appendChild(row);
            });

            card.appendChild(head);
            card.appendChild(secList);
            docList.appendChild(card);
        });
    } catch (err) {
        if (statusText) statusText.textContent = "Backend offline";
        if (docList) {
            docList.innerHTML = `<p style="color:#f87171;font-size:0.82rem;padding:8px;">Could not reach FastAPI at ${API_BASE || "localhost:8000"}. Start uvicorn first.</p>`;
        }
    }
}

async function openDocumentInViewer(docId, secId = null, pageOverride = null) {
    const isSameDoc = currentViewerDocId === docId;
    currentViewerDocId = docId;

    const doc = allDocsCatalog.find((d) => d.doc_id === docId);
    const secObj = doc && secId ? (doc.outline || []).find((s) => s.section_id === secId) : null;
    const targetPage = pageOverride || (secObj && secObj.pages && secObj.pages.length ? secObj.pages[0] : 1);

    const fileUrl = `${API_BASE}/docs/${encodeURIComponent(docId)}`;
    const lowerName = docId.toLowerCase();
    const isPdf = lowerName.endsWith(".pdf");
    const isDocx = lowerName.endsWith(".docx");
    const pageHash = isPdf && targetPage ? `#page=${targetPage}` : "";

    if (viewerTitle) viewerTitle.textContent = secObj ? `${docId}  •  ${secObj.title}` : docId;
    if (openExternalLink) {
        openExternalLink.href = `${fileUrl}${pageHash}`;
        openExternalLink.style.display = "inline-block";
    }
    if (deleteCurrentDocBtn) {
        deleteCurrentDocBtn.style.display = "inline-block";
    }
    if (viewerPlaceholder) viewerPlaceholder.style.display = "none";

    if (isPdf) {
        if (docTextViewer) docTextViewer.style.display = "none";
        if (pdfScrollContainer) pdfScrollContainer.style.display = "flex";
        if (isSameDoc && currentPdfDoc) {
            scrollToPdfPage(targetPage);
        } else {
            await renderSelectablePdf(fileUrl, targetPage);
        }
        return;
    }

    currentPdfDoc = null;
    if (pageIndicator) pageIndicator.style.display = "none";
    if (pdfScrollContainer) pdfScrollContainer.style.display = "none";
    if (!docTextViewer) return;

    docTextViewer.style.display = "block";
    docTextViewer.innerHTML = `<div class="doc-paper-sheet"><p style="color:#64748b;">Loading document...</p></div>`;

    try {
        if (isDocx && window.mammoth) {
            const res = await fetch(fileUrl);
            const arrayBuffer = await res.arrayBuffer();
            const result = await mammoth.convertToHtml({ arrayBuffer });
            docTextViewer.innerHTML = `<div class="doc-paper-sheet">${result.value}</div>`;

            if (secObj && secObj.title) {
                const cleanTitle = secObj.title.trim().toLowerCase();
                const headings = docTextViewer.querySelectorAll("h1, h2, h3, h4, p, strong");
                for (const el of headings) {
                    if (el.textContent.trim().toLowerCase().includes(cleanTitle)) {
                        el.scrollIntoView({ behavior: "smooth", block: "start" });
                        break;
                    }
                }
            }
        } else {
            const res = await fetch(fileUrl);
            const rawText = await res.text();
            const escaped = rawText
                .replace(/&/g, "&amp;")
                .replace(/</g, "&lt;")
                .replace(/>/g, "&gt;");
            docTextViewer.innerHTML = `<div class="doc-paper-sheet"><pre style="white-space:pre-wrap;font-family:inherit;">${escaped}</pre></div>`;
        }
    } catch (err) {
        docTextViewer.innerHTML = `<div class="doc-paper-sheet"><p style="color:#dc2626;">Failed to render document preview.</p></div>`;
    }
}

async function handleUpload(file) {
    if (!file) return;

    const lowerName = file.name.toLowerCase();
    if (!lowerName.endsWith(".pdf") && !lowerName.endsWith(".txt") && !lowerName.endsWith(".docx")) {
        uploadZone.classList.remove("success", "uploading");
        uploadZone.classList.add("error");
        if (uploadHint) uploadHint.textContent = "Only .pdf, .docx, and .txt files are supported.";
        setTimeout(() => {
            uploadZone.classList.remove("error");
            if (uploadHint) uploadHint.textContent = "Drag & drop a file here or click to browse";
        }, 3000);
        if (fileInput) fileInput.value = "";
        return;
    }

    const formData = new FormData();
    formData.append("file", file);

    uploadZone.classList.remove("success", "error");
    uploadZone.classList.add("uploading");
    if (uploadCtaBtn) uploadCtaBtn.textContent = "Indexing...";
    if (uploadHint) uploadHint.textContent = `Parsing TOC for ${file.name}`;
    if (uploadProgress) uploadProgress.style.display = "block";

    try {
        const res = await fetch(`${API_BASE}/documents/upload`, {
            method: "POST",
            body: formData,
        });
        if (!res.ok) {
            const errData = await res.json().catch(() => ({}));
            throw new Error(errData.detail || "Upload failed");
        }

        uploadZone.classList.remove("uploading");
        uploadZone.classList.add("success");
        if (uploadCtaBtn) uploadCtaBtn.textContent = "Uploaded!";
        if (uploadHint) uploadHint.textContent = `${file.name} indexed`;
        await loadDocuments();
    } catch (err) {
        uploadZone.classList.remove("uploading");
        uploadZone.classList.add("error");
        if (uploadCtaBtn) uploadCtaBtn.textContent = "Retry Upload";
        if (uploadHint) uploadHint.textContent = err.message || "Upload failed — check server logs";
    } finally {
        if (uploadProgress) uploadProgress.style.display = "none";
        if (fileInput) fileInput.value = "";
        setTimeout(() => {
            uploadZone.classList.remove("success", "error");
            if (uploadCtaBtn) uploadCtaBtn.textContent = "Upload PDF, DOCX, or TXT";
            if (uploadHint) uploadHint.textContent = "Drag & drop a file here or click to browse";
        }, 2800);
    }
}

async function deleteDocument(docId) {
    try {
        const res = await fetch(`${API_BASE}/documents/${encodeURIComponent(docId)}`, {
            method: "DELETE",
        });
        if (!res.ok) {
            const errData = await res.json().catch(() => ({}));
            throw new Error(errData.detail || `Server returned ${res.status}`);
        }

        if (currentViewerDocId === docId) {
            currentViewerDocId = null;
            currentPdfDoc = null;
            if (viewerTitle) viewerTitle.textContent = "Select a document or section on the left to preview";
            if (pdfScrollContainer) {
                pdfScrollContainer.innerHTML = "";
                pdfScrollContainer.style.display = "none";
            }
            if (docTextViewer) {
                docTextViewer.innerHTML = "";
                docTextViewer.style.display = "none";
            }
            if (viewerPlaceholder) viewerPlaceholder.style.display = "grid";
            if (openExternalLink) openExternalLink.style.display = "none";
            if (deleteCurrentDocBtn) deleteCurrentDocBtn.style.display = "none";
            if (pageIndicator) pageIndicator.style.display = "none";
            setChatScope("", "", "");
            setSelectedSnippet("");
        }

        await loadDocuments();
    } catch (err) {
        alert(`Could not delete document: ${err.message}`);
    }
}



function renderMarkdownSafe(mdText) {
    if (window.marked) {
        marked.setOptions({ breaks: true, gfm: true });
        const rawHtml = marked.parse(mdText || "");
        return window.DOMPurify ? DOMPurify.sanitize(rawHtml) : rawHtml;
    }
    return (mdText || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/\n/g, "<br>");
}



function addMessage(role, text, sections = []) {
    if (!messages) return null;
    const row = document.createElement("div");
    row.className = `msg-row ${role}`;

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";

    if (role === "assistant") {
        bubble.classList.add("markdown-body");
        bubble.innerHTML = renderMarkdownSafe(text);
    } else {
        bubble.textContent = text;
    }

    row.appendChild(bubble);

    if (sections.length) {
        const citeRow = document.createElement("div");
        citeRow.className = "citation-row";
        sections.forEach((s) => {
            const chip = document.createElement("span");
            chip.className = "cite-chip";
            chip.textContent = `${s.doc_id} → ${s.section_id}`;
            chip.title = "Click to open this section in the viewer";
            chip.addEventListener("click", () => {
                setChatScope(s.doc_id, s.section_id, "");
                openDocumentInViewer(s.doc_id, s.section_id);
            });
            citeRow.appendChild(chip);
        });
        row.appendChild(citeRow);
    }

    messages.appendChild(row);
    messages.scrollTop = messages.scrollHeight;
    return row;
}

if (chatForm) {
    chatForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const text = chatInput.value.trim();
        if (!text) return;

        const selectedDoc = scopeDocSelect ? scopeDocSelect.value || null : null;
        const selectedSec = scopeSecSelect ? scopeSecSelect.value || null : null;
        const selectedPage = scopePageInput && scopePageInput.value ? parseInt(scopePageInput.value, 10) : null;
        const quoteToSend = selectedSnippet || null;

        const scopeBadges = [
            selectedDoc,
            selectedSec,
            selectedPage ? `p.${selectedPage}` : null,
        ].filter(Boolean);

        let displayMsg = text;
        if (quoteToSend) {
            const shortQuote = quoteToSend.length > 140 ? quoteToSend.slice(0, 140) + "..." : quoteToSend;
            displayMsg = `> "${shortQuote}"\n\n${displayMsg}`;
        }
        if (scopeBadges.length) {
            displayMsg = `[${scopeBadges.join(" • ")}]\n${displayMsg}`;
        }

        addMessage("user", displayMsg);
        chatInput.value = "";
        if (sendBtn) sendBtn.disabled = true;
        const thinkingRow = addMessage("assistant", "Reading selected text / page & answering...");

        try {
            const res = await fetch(`${API_BASE}/chat`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    message: text,
                    history: chatHistory,
                    doc_id: selectedDoc,
                    section_id: selectedSec,
                    page: selectedPage,
                    selected_text: quoteToSend,
                }),
            });
            const data = await res.json();
            if (thinkingRow) thinkingRow.remove();
            addMessage("assistant", data.reply, data.sections_consulted || []);
            chatHistory.push({ role: "user", content: text });
            chatHistory.push({ role: "assistant", content: data.reply });
            setSelectedSnippet("");
        } catch (err) {
            if (thinkingRow) thinkingRow.remove();
            addMessage("assistant", "Error contacting FastAPI server.");
        } finally {
            if (sendBtn) sendBtn.disabled = false;
            if (chatInput) chatInput.focus();
        }
    });
}

if (uploadZone && fileInput) {
    uploadZone.addEventListener("click", (e) => {
        if (e.target !== fileInput) fileInput.click();
    });
    uploadZone.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            fileInput.click();
        }
    });
    fileInput.addEventListener("change", (e) => handleUpload(e.target.files[0]));
    uploadZone.addEventListener("dragover", (e) => {
        e.preventDefault();
        uploadZone.classList.add("dragover");
    });
    uploadZone.addEventListener("dragleave", () => uploadZone.classList.remove("dragover"));
    uploadZone.addEventListener("drop", (e) => {
        e.preventDefault();
        uploadZone.classList.remove("dragover");
        if (e.dataTransfer.files.length) handleUpload(e.dataTransfer.files[0]);
    });
}

if (refreshBtn) refreshBtn.addEventListener("click", loadDocuments);

if (clearChatBtn) {
    clearChatBtn.addEventListener("click", () => {
        chatHistory.length = 0;
        setSelectedSnippet("");
        if (messages) {
            messages.innerHTML = `
            <div class="msg-row assistant">
              <div class="msg-bubble">Chat cleared. Highlight text on the doc or ask about the current page.</div>
            </div>`;
        }
    });
}
(function initColumnResize() {
    const ws = document.querySelector(".workspace");
    const sidebar = document.querySelector(".sidebar");
    const chatBox = document.querySelector(".chat-container");
    const leftHandle = document.getElementById("resizerSidebar");
    const rightHandle = document.getElementById("resizerChat");
    if (!ws || !sidebar || !chatBox) return;

    let sidebarW = 280;
    let chatW = 410;

    function applyColumns() {
        if (ws.classList.contains("viewer-hidden")) {
            ws.style.gridTemplateColumns = `${sidebarW}px 1fr`;
        } else {
            ws.style.gridTemplateColumns = `${sidebarW}px 1fr ${chatW}px`;
        }
    }

    function startDrag(handle, onMove) {
        if (!handle) return;
        handle.addEventListener("mousedown", (e) => {
            if (e.button !== 0) return;
            e.preventDefault();
            e.stopPropagation();

            const startX = e.clientX;
            const startSidebarW = sidebar.getBoundingClientRect().width;
            const startChatW = chatBox.getBoundingClientRect().width;

            handle.classList.add("dragging");
            document.body.classList.add("resizing-cols");

            const moveFn = (ev) => {
                onMove(ev.clientX - startX, startSidebarW, startChatW);
                applyColumns();
            };

            const upFn = () => {
                handle.classList.remove("dragging");
                document.body.classList.remove("resizing-cols");
                document.removeEventListener("mousemove", moveFn);
                document.removeEventListener("mouseup", upFn);
            };

            document.addEventListener("mousemove", moveFn);
            document.addEventListener("mouseup", upFn);
        });
    }

    startDrag(leftHandle, (dx, startSidebarW) => {
        const maxSidebar = Math.max(220, ws.clientWidth - chatW - 260);
        sidebarW = Math.max(180, Math.min(maxSidebar, startSidebarW + dx));
    });

    startDrag(rightHandle, (dx, _startSidebarW, startChatW) => {
        const maxChat = Math.max(280, ws.clientWidth - sidebarW - 260);
        chatW = Math.max(260, Math.min(maxChat, startChatW - dx));
    });
})();


loadDocuments();
