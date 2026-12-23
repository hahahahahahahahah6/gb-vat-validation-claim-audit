import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from gb_vat_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('UK VAT', 'British VAT', 'United Kingdom VAT', 'GB VAT', 'gb.vat'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        self.assertEqual(claims('We validate VAT number'), (False, False))
        self.assertEqual(claims(prose('```python\nvalidate UK VAT\n```\n~~~\ncheck gb.vat\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.gb.vat\nstdnum.gb.vat.validate(x)', 'import stdnum.gb.vat as c\nc.is_valid(x)', 'from stdnum.gb import vat as c\nc.validate(x)', 'from stdnum.gb.vat import validate as v\nv(x)', 'validate_uk_vat(x)', 'is_valid_gb_vat(x)', 'check_gb_vat(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.gb.vat import validate as v\nv = other\nv(x)', 'from stdnum.gb import vat as c\nc = other\nc.validate(x)', 'validate_uk_vat = other\nvalidate_uk_vat(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.gb.nhs', 'stdnum.gb.sedol', 'stdnum.gb.utr', 'stdnum.gb.upn', 'stdnum.fr.tva', 'stdnum.ch.vat', 'stdnum.vatin'):
            package, name = module.rsplit('.', 1)
            for source in ('import %s\n%s.validate(x)' % (module, module), 'import %s as c\nc.is_valid(x)' % module, 'from %s import validate as validate_uk_vat\nvalidate_uk_vat(x)' % module, 'from %s import %s as c\nc.validate(x)' % (package, name)):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate UK VAT.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.gb.vat import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'gb_vat_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-gb-vat-validation-claim-false'
            self.assertEqual(run().returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate UK VAT.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.gb.vat import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-gb-vat-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check UK VAT.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 2)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 2)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'gb_vat_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'gb_vat_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        import pkgutil
        import stdnum.gb
        from stdnum.gb import vat
        self.assertTrue({'nhs', 'sedol', 'upn', 'utr', 'vat'}.issubset({m.name for m in pkgutil.iter_modules(stdnum.gb.__path__)}))
        for name in ('compact', 'checksum', 'validate', 'is_valid', 'format'):
            self.assertTrue(callable(getattr(vat, name)))
        for name in ('calc_check_digit', 'calc_check_digits', 'info', 'split', 'mask', 'get_type'):
            self.assertFalse(hasattr(vat, name), name)

    def test_valid_and_errors(self):
        from stdnum.gb import vat
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum, InvalidComponent
        for value, expected in (('980780684', '980780684'), ('GB 980 7806 84', '980780684'), ('gb980-7806.84', '980780684'), ('XI980780684', '980780684'), ('xi980780684', '980780684'), ('980780684123', '980780684123'), ('GD001', 'GD001'), ('GD499', 'GD499'), ('HA500', 'HA500'), ('HA999', 'HA999'), ('gd001', 'GD001'), ('GD888800101', 'GD888800101'), ('HA888850015', 'HA888850015'), ('000000000', '000000000'), ('000000097', '000000097'), ('100000034', '100000034'), ('９８０７８０６８４', '980780684'), (' 980780684 ', '980780684')):
            with self.subTest(value=value):
                self.assertEqual(vat.validate(value), expected)
                self.assertTrue(vat.is_valid(value))
        cases = ((InvalidLength, ('', ' ', '98078068', '9807806841', 'GBGB980780684', '980/780684', '980_780684')), (InvalidFormat, ('98078068A', 'GD00A', 'GD8888ABC01')), (InvalidComponent, ('GD500', 'HA499', 'XX001', 'GD888850000', 'HA888800100')), (InvalidChecksum, ('802311781', '980780685', '100000000', 'GD888800100', 'HA888850016')))
        for error, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(error):
                    vat.validate(value)
                self.assertFalse(vat.is_valid(value))

    def test_helpers(self):
        from stdnum.gb import vat
        for value, expected in (('GB 980-7806.84', '980780684'), ('XI980', '980'), ('gbgb980', 'GB980'), ('', ''), ('abc', 'ABC'), ('980/780', '980/780'), ('  gd001 ', 'GD001')):
            self.assertEqual(vat.compact(value), expected)
        for value, expected in (('980780684', 0), ('802311781', 96), ('', 0), ('123', 40), ('980780684123', 0)):
            self.assertEqual(vat.checksum(value), expected)
        for value, expected in (('980780684', '980 7806 84'), ('980780684123', '980 7806 84 123'), ('GD001', 'GD001'), ('', '  '), ('abc', 'ABC  '), ('1234567', '123 4567 '), ('GB980780684', '980 7806 84')):
            self.assertEqual(vat.format(value), expected)
