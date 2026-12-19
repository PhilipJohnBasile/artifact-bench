import os
from playwright.sync_api import sync_playwright, expect
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from artifact_bench.store import Shelf
from artifact_bench.web import BenchServer
with TemporaryDirectory() as d, sync_playwright() as pw:
 s=Shelf(Path(d)/'test.sqlite3')
 with BenchServer(0,s) as server:
  t=Thread(target=server.serve_forever,daemon=True);t.start()
  try:
   b=pw.chromium.launch(executable_path=os.environ.get('BENCH_CHROMIUM'),args=['--disable-gpu'],headless=True)
   p=b.new_page(viewport={'width':390,'height':844})
   p.set_default_timeout(8000)
   p.goto(server.origin)
   p.get_by_role('link',name='Try the sample').click()
   expect(p.get_by_label('Title',exact=True)).to_have_value('Launch readiness')
   assert not s.list()
   p.get_by_role('link',name='New artifact').click()
   p.locator('#artifact-file').set_input_files(str(Path('examples/launch-readiness.html').resolve()))
   expect(p.get_by_role('status')).to_have_text('Source imported. Review it, then publish to save.')
   p.get_by_label('Title', exact=True).fill('Launch readiness')
   p.get_by_role('button',name='Save artifact').click()
   p.get_by_role('link',name='Run preview').click()
   frame=p.frame_locator('iframe')
   frame.get_by_role('checkbox',name='Prepare release notes').check()
   expect(frame.locator('#count')).to_have_text('2 of 4 milestones complete')
   p.get_by_label('Section or element').fill('Launch meter')
   p.get_by_label('Feedback').fill('Verify the total before the launch.')
   p.get_by_role('button',name='Add note').click()
   expect(p.get_by_text('Verify the total before the launch.')).to_be_visible()
   p.get_by_role('button',name='Resolve').click()
   expect(p.get_by_text('Launch meter · Resolved')).to_be_visible()
   p.get_by_role('link',name='Revise source').click()
   p.get_by_role('button',name='Publish version').click()
   p.get_by_role('link',name='v1',exact=True).click()
   p.get_by_role('button',name='Make active').click()
   expect(p.get_by_role('link',name='v1 · active',exact=True)).to_be_visible()
   assert p.evaluate('document.documentElement.scrollWidth')==390
   p.get_by_role('link',name='New artifact').click()
   p.get_by_label('Source', exact=True).fill('```markdown\n# Imported from chat\n```')
   p.get_by_role('button',name='Remove outer code fence').click()
   expect(p.get_by_label('Source',exact=True)).to_have_value('# Imported from chat')
   expect(p.get_by_label('Format',exact=True)).to_have_value('markdown')
   p.get_by_label('Title',exact=True).fill('Chat draft')
   p.get_by_role('button',name='Save artifact').click()
   expect(p.get_by_role('heading',name='Imported from chat')).to_be_visible()
   p.get_by_role('link',name='Artifact Bench',exact=True).click()
   p.get_by_role('searchbox',name='Search artifacts').fill('Chat draft')
   p.get_by_role('button',name='Search',exact=True).click()
   expect(p.get_by_role('link',name='Chat draft')).to_be_visible()
   expect(p.get_by_role('link',name='Launch readiness')).to_have_count(0)
   p.get_by_role('link',name='New artifact').click()
   transfer = p.evaluate_handle("""() => {
     const transfer = new DataTransfer();
     transfer.items.add(new File(['# Drop fixture'], 'dragged.md', {type:'text/markdown'}));
     return transfer;
   }""")
   p.locator('#import-drop').dispatch_event('drop', {"dataTransfer": transfer})
   expect(p.get_by_label('Title',exact=True)).to_have_value('dragged')
   expect(p.get_by_label('Source',exact=True)).to_have_value('# Drop fixture')
   print('PASS: Chromium at 390px: sample draft, file import, interactive preview, feedback, revision, rollback, Markdown render, and search.')
   b.close()
  finally: server.shutdown();t.join()
