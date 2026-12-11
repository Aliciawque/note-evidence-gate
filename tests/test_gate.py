import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / 'note_evidence_gate.py'

class GateTest(unittest.TestCase):
    def invoke(self, note, *, groups=None, heading='Timing', mode='section', budget=100,
               minimum=0, patch=None, make_link=False):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            p=root/'note.md'
            blob=note.encode('utf-8')
            if make_link:
                target=root/'real.md'
                target.write_bytes(blob)
                try:
                    p.symlink_to(target)
                except OSError:
                    self.skipTest('creating symlinks is not allowed')
            else:
                p.write_bytes(blob)
            c={'id':'fixture','note':'note.md','sha256':hashlib.sha256(blob).hexdigest(),
               'url':'https://example.org/lamp','heading':heading,'expect_mode':mode,
               'evidence':groups if groups is not None else {'keep':['1.25 ms']}}
            if patch:
                c.update(patch)
            cfg={'budget_percent':budget,'min_section_percent':minimum,'cases':[c]}
            path=root/'manifest.json'
            path.write_text(json.dumps(cfg),encoding='utf-8')
            p=subprocess.run([sys.executable,str(CLI),str(path)],capture_output=True,text=True)
            return p.returncode,json.loads(p.stdout) if p.stdout else p.stderr

    def test_preserve_expected_evidence_with_alternative(self):
        code, r=self.invoke('# Meta\n\n## Timing\n1.25 ms\n## Other\nnothing',
                            groups={'value':['1.250 ms','1.25 ms']},minimum=100)
        self.assertEqual(code,0)
        self.assertLess(r['cases'][0]['returned_bytes'],r['cases'][0]['full_bytes'])

    def test_regression_when_smaller_section_drops_qualifier(self):
        code,r=self.invoke('## Timing\n1.25 ms\n## Scope\nPass only.',
                           groups={'time':['1.25 ms'],'not_frame':['Pass only.']})
        self.assertEqual(code,1)
        self.assertEqual(r['cases'][0]['missing_evidence_groups'],['not_frame'])
        self.assertEqual(r['cases'][0]['mode'],'section')

    def test_full_baseline_must_have_gold(self):
        code,e=self.invoke('## Timing\n1.24 ms')
        self.assertEqual(code,2)
        self.assertIn('baseline misses',e)

    def test_missing_and_ambiguous_fallback(self):
        for txt,reason in [('## Details\n1.25 ms','missing_heading'),('## Timing\n1.25 ms\n## Timing\nother','ambiguous_heading')]:
            with self.subTest(reason=reason):
                code,r=self.invoke(txt,mode='full_fallback')
                self.assertEqual(code,0)
                self.assertEqual(r['cases'][0]['fallback_reason'],reason)
                self.assertEqual(r['cases'][0]['full_bytes'],r['cases'][0]['returned_bytes'])

    def test_unexpected_fallback_and_coverage_gate(self):
        txt='## Details\n1.25 ms'
        code,r=self.invoke(txt)
        self.assertEqual(code,1)
        code,r=self.invoke(txt,mode='full_fallback',minimum=1)
        self.assertEqual(code,1)
        self.assertFalse(r['totals']['section_rate_pass'])

    def test_fenced_headings_and_nonclosing_fence_ignored(self):
        txt='~~~md\n## Timing\nnot it\n~~~ still code\n## Timing\nstill code\n~~~~\n## Timing ##\n1.25 ms\n'
        code,r=self.invoke(txt)
        self.assertEqual(code,0)
        self.assertEqual(r['totals']['section_cases'],1)

    def test_h1_ends_section_and_h3_stays(self):
        note='## Timing\n### Per stage\n1.25 ms\n# Other\nnot evidence\n'
        code,r=self.invoke(note,groups={'time':['1.25 ms'],'scope':['not evidence']})
        self.assertEqual(code,1)
        self.assertEqual(r['cases'][0]['missing_evidence_groups'],['scope'])

    def test_bom_does_not_hide_first_heading(self):
        code,r=self.invoke("\ufeff## Timing\n1.25 ms\n## Other\nrest")
        self.assertEqual(code,0)
        self.assertEqual(r["cases"][0]["mode"],"section")

    def test_utf8_json_bytes_preserve_crlf(self):
        note='# 标题\r\n## Timing\r\n证据：1.25 ms\r\n## Other\r\n'
        code,r=self.invoke(note)
        wrap=lambda s:len(json.dumps(dict(url='https://example.org/lamp',markdown=s),ensure_ascii=False,separators=(',',':')).encode('utf8'))
        self.assertEqual(code,0)
        self.assertEqual(r['cases'][0]['full_bytes'],wrap(note))
        self.assertEqual(r['cases'][0]['returned_bytes'],wrap('## Timing\r\n证据：1.25 ms\r\n'))

    def test_max_budget_distinct_from_evidence(self):
        code,r=self.invoke('## Timing\n1.25 ms\n## Other\ntext',budget=10)
        self.assertEqual(code,1)
        self.assertTrue(r['cases'][0]['case_pass'])
        self.assertFalse(r['totals']['budget_pass'])

    def test_bad_digest_and_citation(self):
        for p in [{'sha256':'a'*64},{'url':'http://example.org'},{'url':'https://user:pw@example.org'}]:
            self.assertEqual(self.invoke('## Timing\n1.25 ms',patch=p)[0],2)

    def test_local_only_regular_files(self):
        for p in ['../note.md','https://example.org/note.md','./note.md']:
            self.assertEqual(self.invoke('## Timing\n1.25 ms',patch={'note':p})[0],2)
        self.assertEqual(self.invoke('## Timing\n1.25 ms',make_link=True)[0],2)

    def test_demo(self):
        report=subprocess.run([sys.executable,str(CLI),str(CLI.parent/'examples'/'manifest.json')],
                              capture_output=True,text=True,check=True)
        self.assertTrue(json.loads(report.stdout)['pass'])

if __name__ == '__main__':
    unittest.main()
