"""Mandatory isolation matrix before the normal early/full Windows suites."""
import os
import subprocess
import sys
import time

PREFIX='test_import_integration_ui.ImportIntegrationTests.'
BOTH=PREFIX+'test_fix02_selection_window_click_pc_and_mobile'
PC=PREFIX+'test_fix02_selection_window_click_pc_only'
MOBILE=PREFIX+'test_fix02_selection_window_click_mobile_only'
PRIOR=PREFIX+'test_fix02_mobile_review_custom_unit_commits_original'
CASES=(('aislada PC+móvil',(BOTH,)),('PC aislada',(PC,)),('móvil aislada',(MOBILE,)),
       ('precedente móvil y repetición en el mismo proceso',(PRIOR,BOTH,BOTH)))


def main():
    failures=[]
    deadline=time.monotonic()+480
    for backend in ('offscreen','windows'):
        for label,names in CASES:
            remaining=deadline-time.monotonic()
            if remaining<=0:
                print('[DIAG IMPORT] presupuesto agotado; matriz incompleta, fallo obligatorio',flush=True)
                return 1
            env=dict(os.environ,QT_QPA_PLATFORM=backend,HC_EXPECT_IMPORT_BACKEND=backend,PYTHONFAULTHANDLER='1',PYTHONUNBUFFERED='1')
            if backend=='windows': env['HC_REQUIRE_NATIVE_SELECTION']='1'
            else: env.pop('HC_REQUIRE_NATIVE_SELECTION',None)
            print(f'\n[DIAG IMPORT] {backend}: {label}',flush=True)
            try:
                result=subprocess.run([sys.executable,'-X','faulthandler','-u','-m','scripts.run_tests',*names],env=env,timeout=min(remaining,150 if len(names)==1 else 390))
                code=result.returncode
                print(f'[DIAG IMPORT] exit={code} (0x{code & 0xffffffff:08X})',flush=True)
            except subprocess.TimeoutExpired:
                code=124
                print('[DIAG IMPORT] timeout externo; proceso no satisfactorio',flush=True)
            if code!=0: failures.append((backend,label,code))
    print(f'[DIAG IMPORT] resultados fallidos: {failures}',flush=True)
    return int(bool(failures))


if __name__=='__main__':
    sys.exit(main())
