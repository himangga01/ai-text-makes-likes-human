import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engine_runtime import workflow

def p1_report():
    return {'genre':'essay','change_rate':{'rate':0.17,'scope':'전문','verdict':'OK'},
            's1_targets':[{'metric':'comma_segment_length','z_before':6.21,'z_after':6.17,'verdict':'미달'}],
            'antithesis':{'before':0,'after':0,'verdict':'스킵 (원문 대구 < 5)'},'golden':[],
            'sentence_touch':{'rate':0.75,'touched':9,'total':12},'numbers_dropped':[],
            'modality':{'lost_pairs':[],'uncertain_pairs':[],
                        'counts':{'deontic':{'before':0,'after':0},'hedge':{'before':0,'after':0}},'verdict':'OK'},
            'gate':{'exit_code':1,'verdict':'WARN — 경고. 사용자 고지 + finalize 승급'}}

class GateReasonTest(unittest.TestCase):
    def test_rejects_every_missing_unknown_or_malformed_nested_axis(self):
        report = p1_report()
        self.assertEqual(workflow.warning_reasons(report, 1)['codes'], ['P1_STYLE_TARGET'])
        paths = [('change_rate',), ('antithesis',), ('sentence_touch',), ('gate',),
                 ('modality',), ('modality','counts'), ('modality','counts','deontic'),
                 ('modality','counts','hedge')]
        for path in paths:
            original = report
            for key in path:
                original = original[key]
            for missing in [None, *original]:
                probe = copy.deepcopy(report)
                axis = probe
                for key in path:
                    axis = axis[key]
                if missing is None:
                    axis['future_warning'] = {'kind':'fidelity','failed':True}
                else:
                    del axis[missing]
                with self.subTest(path=path, missing=missing):
                    self.assertEqual(workflow.warning_reasons(probe, 1)['codes'], ['UNKNOWN'])
        mutations = [lambda p:p.update(sentence_touch=None),
                     lambda p:p['sentence_touch'].update(rate=float('nan')),
                     lambda p:p['sentence_touch'].update(touched=True),
                     lambda p:p['sentence_touch'].update(total=-1),
                     lambda p:p['gate'].update(verdict=None),
                     lambda p:p['gate'].update(exit_code=True),
                     lambda p:p['change_rate'].update(scope=[]),
                     lambda p:p['modality']['counts']['hedge'].update(before='0')]
        for index, mutate in enumerate(mutations):
            probe = copy.deepcopy(report)
            mutate(probe)
            with self.subTest(malformed=index):
                self.assertEqual(workflow.warning_reasons(probe, 1)['codes'], ['UNKNOWN'])

    def test_real_30_50_boundaries_keep_existing_gate_policy_from_400_characters(self):
        with tempfile.TemporaryDirectory() as directory:
            before, after = Path(directory)/'before.txt', Path(directory)/'after.txt'
            # Hangul placeholders: changed Latin words are a separate name_changed hard failure.
            before.write_text('가' * 400, encoding='utf-8')
            for changed in (29, 30, 49, 50):
                after.write_text('가' * (400-4*changed) + '나' * (4*changed), encoding='utf-8')
                first = workflow.verify(before, after)
                second = workflow.verify(before, after, attempt=2)
                with self.subTest(changed=changed):
                    self.assertEqual('P0_CHANGE_RATE' in first['warningReasons']['codes'], changed >= 30)
                    if changed >= 50:
                        self.assertEqual(first['gate']['exit_code'], 2)
                        self.assertEqual(second['policy'], 'rollback')
                    else:
                        self.assertLess(first['gate']['exit_code'], 2)
                    if changed >= 30:
                        self.assertEqual(first['policy'], 'retry')

    def test_short_texts_warn_at_55_and_abort_at_75_percent(self):
        # Vendor 2.5.3: up to 150 characters the rate grows with a few word edits, so the thresholds are higher.
        with tempfile.TemporaryDirectory() as directory:
            before, after = Path(directory)/'before.txt', Path(directory)/'after.txt'
            before.write_text('가' * 100, encoding='utf-8')
            for changed, exit_code, policy in ((30, 0, 'accept'), (54, 0, 'accept'), (55, 1, 'retry'), (74, 1, 'retry'),
                                               (75, 2, 'retry')):
                after.write_text('가' * (100-changed) + '나' * changed, encoding='utf-8')
                first = workflow.verify(before, after)
                with self.subTest(changed=changed):
                    self.assertEqual((first['gate']['exit_code'], first['policy']), (exit_code, policy))
                    self.assertEqual('P0_CHANGE_RATE' in first['warningReasons']['codes'], changed >= 55)

    def test_a_short_text_rate_the_vendor_accepts_does_not_turn_p1_into_a_retry(self):
        report = p1_report()
        report['change_rate']['rate'] = 0.42
        self.assertEqual(workflow.warning_reasons(report, 1)['codes'], ['P1_STYLE_TARGET'])

    def test_real_recorded_candidate_is_accepted_without_retry(self):
        # Under vendor 2.3.2 this recorded reply raised a P1-only advisory: comma_segment_length z +6.21 on a text
        # without a single comma. Vendor 2.4.x leaves that metric out below three commas (upstream #130, efc9dd1),
        # so P1 is now N/A here and the reply is a plain accept.
        fixture = json.loads((ROOT / 'tests/fixtures/direct-live-quality.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as directory:
            before, after = Path(directory)/'before.txt', Path(directory)/'after.txt'
            before.write_text(fixture['source'], encoding='utf-8')
            after.write_text(fixture['candidate'], encoding='utf-8')
            first = workflow.verify(before, after)
            second = workflow.verify(before, after, attempt=2)
            after.write_text(fixture['source'], encoding='utf-8')
            unchanged = workflow.verify(before, after)
        for result in (first, second):
            self.assertEqual(result['gate']['exit_code'], 0)
            self.assertEqual(result['policy'], 'accept')
            self.assertEqual(result['warningReasons'], {'version': 1, 'codes': []})
            self.assertNotIn('advisoryReasons', result)
            self.assertEqual(result['hardFailures'], [])
        # An unchanged source must never be sent back for a retry.
        self.assertEqual(unchanged['policy'], 'accept')

    def test_p1_only_warning_is_advisory_and_does_not_retry(self):
        # Comma-chained clauses keep the comma metrics far above the human band; a one-word edit cannot reach the
        # P1 target, and nothing else warns.
        source = ("오늘은 회의가 있었고, 팀장은 일정이 늦어졌다고 말했고, 우리는 원인을 찾았다. "
                  "개발팀은 서버를 점검했고, 기획팀은 문서를 고쳤고, 디자인팀은 화면을 다듬었다. "
                  "고객은 답장을 기다렸고, 영업팀은 전화를 돌렸고, 지원팀은 메일을 보냈다. "
                  "저녁에는 결과를 모았고, 내일은 다시 확인하기로 했고, 모두 일찍 퇴근했다.\n")
        with tempfile.TemporaryDirectory() as directory:
            before, after = Path(directory)/'before.txt', Path(directory)/'after.txt'
            before.write_text(source, encoding='utf-8')
            after.write_text(source.replace('저녁에는', '저녁엔'), encoding='utf-8')
            first = workflow.verify(before, after)
            second = workflow.verify(before, after, attempt=2)
        for result in (first, second):
            self.assertEqual(result['gate']['exit_code'], 0)
            self.assertEqual(result['policy'], 'accept')
            self.assertEqual(result['warningReasons'], {'version': 1, 'codes': []})
            self.assertEqual(result['advisoryReasons'], ['P1_STYLE_TARGET'])
            self.assertEqual(result['hardFailures'], [])

    def test_p1_with_another_warning_still_retries(self):
        with tempfile.TemporaryDirectory() as directory:
            before, after = Path(directory)/'before.txt', Path(directory)/'after.txt'
            before.write_text('가' * 100, encoding='utf-8')
            after.write_text('가' * 40 + '나' * 60, encoding='utf-8')
            first = workflow.verify(before, after)
        self.assertIn('P0_CHANGE_RATE', first['warningReasons']['codes'])
        self.assertEqual(first['policy'], 'retry')
        self.assertNotIn('advisoryReasons', first)

    def test_classifies_mixed_missing_and_unknown_reports_closed(self):
        report = p1_report()
        self.assertEqual(workflow.warning_reasons(report,1)['codes'], ['P1_STYLE_TARGET'])
        mutations = [
            lambda p:p.pop('golden'), lambda p:p.update(future_warning=True),
            lambda p:p['change_rate'].update(rate=0.55),
            lambda p:p['antithesis'].update(verdict='unknown'),
            lambda p:p['modality'].update(verdict='unknown'),
            lambda p:p['s1_targets'][0].update(extra='unknown'),
            lambda p:p['golden'].append({'code':'new','message':'advisory'}),
            lambda p:p['modality']['uncertain_pairs'].append({}),
            lambda p:p['modality']['lost_pairs'].append({}),
            lambda p:p['antithesis'].update(before=5,after=0),
            lambda p:p['numbers_dropped'].append('12'),
            lambda p:p['s1_targets'][0].update(z_after=None),
            lambda p:p['s1_targets'][0].update(metric='unknown'),
            lambda p:p['s1_targets'][0].update(verdict='unknown'),
        ]
        for mutation in mutations:
            probe=copy.deepcopy(report); mutation(probe)
            with self.subTest(probe=probe):
                self.assertNotEqual(workflow.warning_reasons(probe,1)['codes'],['P1_STYLE_TARGET'])
        self.assertNotEqual(workflow.warning_reasons(report,1,'metrics unavailable')['codes'],['P1_STYLE_TARGET'])

if __name__ == '__main__': unittest.main()
