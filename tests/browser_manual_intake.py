"""Real Flask/Chromium local posting, PDF/DOCX, HR approval and recovery journey."""
import argparse
from io import BytesIO
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright

from browser_hr_acceptance import serve
from test_manual_intake import SyntheticProvider, documents, settings
from jobinja import openai_provider
from jobinja.api import create_app
from jobinja.storage import JsonApplicationStore


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium',required=True)
    parser.add_argument('--screenshots',type=Path)
    args=parser.parse_args()
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    with TemporaryDirectory(prefix='jobinja-manual-browser-') as tmp, sync_playwright() as pw:
        root=Path(tmp)
        config=settings(root)
        SyntheticProvider.calls=0
        browser=pw.chromium.launch(executable_path=args.chromium)
        with patch.object(openai_provider,'OpenAIEvaluationProvider',SyntheticProvider):
            with serve(browser,create_app(config)) as page:
                page.set_viewport_size({'width':1440,'height':900})
                l=page.locator
                l('#token').fill('synthetic-token'); l('#token').press('Enter')
                expect(l('#total')).not_to_have_text('—')
                l('[data-page="jobs"]').click()
                l('#new-job').click()
                l('[name=job_title]').fill('Synthetic Local Reporting')
                l('[name=description]').fill('Review reporting quality.')
                l('#manager button[type=submit]').click()
                expect(l('#manage')).to_be_hidden()
                def upload(filename,content,expected):
                    l('#job-list').get_by_role('button',name='ثبت متقاضی').click()
                    l('[name=name]').fill('Synthetic '+filename)
                    l('[name=resume]').set_input_files({'name':filename,'mimeType':'application/octet-stream','buffer':content})
                    with page.expect_response('**/applicants') as response:
                        l('#manager button[type=submit]').click()
                    assert response.value.status==expected
                    if expected==201:
                        expect(l('#manage')).to_be_hidden()
                    else:
                        expect(l('#manage-error')).not_to_be_empty()
                        l('#cancel-manage').click()
                files=documents()
                upload('damaged.pdf',b'%PDF-1.4\nbroken',400)
                for name,content in files.items(): upload(name,content,201)
                upload('resume.pdf',files['resume.pdf'],409)
                expect(l('#total')).to_have_text('۲')
                assert SyntheticProvider.calls==0
                l('#job-list').get_by_role('button',name='تنظیم معیارهای ارزیابی').click()
                l('[name=token]').fill('synthetic-hr-token')
                l('[name=criteria]').fill('100 | Review reporting quality')
                l('#manager button[type=submit]').click()
                expect(l('#manage')).to_be_hidden()
                l('[data-page="evaluations"]').click()
                expect(l('#rubric-list .badge')).to_have_text('مسدود')
                l('#rubric-list').get_by_role('button',name='تأیید ارزیابی بیرونی').click()
                l('[name=token]').fill('synthetic-hr-token')
                l('[name=approved_by]').fill('Synthetic HR')
                l('[name=expires]').fill('2090-02-01T10:00')
                page.once('dialog',lambda dialog:dialog.accept())
                l('#manager button[type=submit]').click()
                expect(l('#rubric-list .badge')).to_have_text('تأیید معتبر')
                l('[data-page="applicants"]').click()
                expect(l('#applicant-rows tr')).to_have_count(2)
                for i in range(2):
                    l('#applicant-rows tr').nth(i).get_by_role('button').first.click()
                    retry=page.get_by_role('button',name='تلاش مجدد پردازش')
                    expect(retry).to_be_visible()
                    with page.expect_response('**/retry') as response:
                        retry.click()
                    assert response.value.status==200
                    expect(page.get_by_text('امتیاز ۱۰۰ از ۱۰۰',exact=True)).to_be_visible()
                    l('.workflow-editor select').select_option('shortlisted')
                    l('.workflow-editor textarea').fill('Synthetic browser review')
                    l('.workflow-editor button.primary').click()
                    expect(l('#notice')).to_contain_text('ذخیره شد')
                    page.keyboard.press('Escape')
                assert SyntheticProvider.calls==2
                l('[data-page="reports"]').click()
                with page.expect_download() as downloaded:
                    page.get_by_role('button',name='دریافت فایل').click()
                book=load_workbook(BytesIO(Path(downloaded.value.path()).read_bytes()))
                assert book.active.max_row==3 and all(book.active[f'E{i}'].value==100 for i in (2,3))
                book.close()
                for width,height in ((1440,900),(768,1024),(375,812)):
                    page.set_viewport_size({'width':width,'height':height})
                    l('[data-page="applicants"]').click()
                    expect(l('#applicant-rows tr')).to_have_count(2)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
                    if args.screenshots:
                        args.screenshots.mkdir(parents=True,exist_ok=True)
                        page.screenshot(path=args.screenshots/f'manual-applicants-{width}.png')
                    l('#applicant-rows tr').first.get_by_role('button').first.click()
                    expect(l('.workflow-editor textarea')).to_have_value('Synthetic browser review')
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
                    if args.screenshots: page.screenshot(path=args.screenshots/f'manual-detail-{width}.png')
                    page.keyboard.press('Escape')
                print('PASS Chromium local posting, PDF/DOCX, malformed/duplicate rejection, exact HR approval, retry, scores, HR stages, Excel and three viewports')
            with serve(browser,create_app(config)) as page:
                l=page.locator
                l('#token').fill('synthetic-token'); l('#token').press('Enter')
                expect(l('#total')).to_have_text('۲')
                l('[data-page="applicants"]').click()
                expect(l('#applicant-rows tr')).to_have_count(2)
                l('#applicant-rows tr').first.get_by_role('button').first.click()
                expect(l('.workflow-editor textarea')).to_have_value('Synthetic browser review')
            browser.close()
        rows=JsonApplicationStore(config['DATA_DIR']/'applications.json').records()
        assert len(rows)==2 and all(r.extracted_text and r.evaluation and r.evaluation.score==100 for r in rows)
        assert SyntheticProvider.calls==2
        print('PASS restart, persisted canonical records, extraction, scoring and notes; two synthetic provider calls')


if __name__=='__main__':
    main()
