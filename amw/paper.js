document.addEventListener("click", async (event) => {
    const toggle = event.target.closest("button.summary-toggle");
    if (toggle) {
        const abstract = document.getElementById(toggle.getAttribute("aria-controls"));
        abstract.hidden = !abstract.hidden;
        toggle.setAttribute("aria-expanded", String(!abstract.hidden));
        return;
    }

    const link = event.target.closest("a[data-filename]");
    if (!link || event.defaultPrevented || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey || event.button !== 0) return;

    event.preventDefault();
    if (link.getAttribute("aria-busy") === "true") return;
    const status = link.parentElement.querySelector("[role=status]");
    link.setAttribute("aria-busy", "true");
    status.textContent = "Preparing the PDF…";
    try {
        const response = await fetch(link.href, {credentials: "omit"});
        if (!response.ok || !response.headers.get("content-type")?.startsWith("application/pdf")) {
            throw new Error("PDF unavailable");
        }
        const url = URL.createObjectURL(await response.blob());
        const download = document.createElement("a");
        download.href = url;
        download.download = link.dataset.filename;
        document.body.append(download);
        download.click();
        download.remove();
        setTimeout(() => URL.revokeObjectURL(url), 60_000);
        status.textContent = "";
    } catch {
        status.textContent = "Download unavailable. ";
        const direct = document.createElement("a");
        direct.href = link.href;
        direct.textContent = "Open the PDF on arXiv";
        status.append(direct);
    } finally {
        link.removeAttribute("aria-busy");
    }
});
