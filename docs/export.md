# Take an artifact to another platform

Open a saved artifact, choose a version, then select **Export**. Exports include only that version, not the local database, review notes, or other versions. A file download does not publish or upload anything.

| Destination | File to use | How to bring it in |
| --- | --- | --- |
| Cloudflare Pages | **Website ZIP** | Upload the ZIP to a Pages Direct Upload project. [Cloudflare instructions](https://developers.cloudflare.com/pages/get-started/direct-upload/) |
| Netlify Drop | **Website ZIP** | Unzip and drop the folder containing `index.html`. [Netlify instructions](https://docs.netlify.com/start/quickstarts/netlify-drop-quickstart/) |
| GitHub Pages | **Website ZIP** | Unzip into the selected publishing source. The ZIP includes a root `index.html` and a `.nojekyll` marker. [GitHub instructions](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site) |
| Vercel | **Website ZIP** | Unzip into a static project root and deploy without a build step. [Vercel instructions](https://vercel.com/docs/builds/configure-a-build) |
| Local browsers, static hosting, or HTML editors | **Original HTML**, **Standalone HTML** or the ZIP's `index.html` | Open or import the file. No Artifact Bench service, SDK, or build is required. |
| Word or Google Docs | **Editable Word (.docx)** for Markdown or text | Open in Word or upload to Drive and open in Google Docs. [Google Docs instructions](https://support.google.com/docs/answer/9406611) |
| Notion | **Original Markdown / text** or **Editable Word** | Use Notion's Import menu and select the matching format. [Notion instructions](https://www.notion.com/help/import-data-into-notion) |
| Markdown editors, Git repositories, and AI apps that accept files | **Original** | Open or attach the unchanged `.md`, `.txt`, or `.html` file as supported by the destination. To bring it back to Bench, use the gallery's file picker or drop zone. |

Interactive HTML keeps its JavaScript when opened as a web page. Document apps cannot run it. Exported HTML does **not** have Bench's sandbox; only open or publish HTML from trusted sources and check it for secrets. A website ZIP contains exactly the entry page and the GitHub Pages marker. It does not fetch scripts, bundle external assets, or convert an app that needs its own backend into a standalone app.

The DOCX conversion supports basic headings, emphasis, lists, quotes, code, and tables. Links include their URLs as text. Embedded media, custom HTML, and exact Markdown layout are not preserved. Use **Original** when fidelity matters. For a PDF of a noninteractive document, open its standalone HTML and use your browser's Print to PDF.

The formats are checked locally; the project does not log in to or deploy to these platforms.

## Automate exports

```sh
artifact-bench export launch-readiness --version 1 --format web-zip --output launch-site.zip
artifact-bench export planning-notes --format docx --output planning-notes.docx
```

Omit `--version` for the current active version. `--format` accepts `source`, `html`, `web-zip`, or `docx`. The CLI will not overwrite an existing output file.
