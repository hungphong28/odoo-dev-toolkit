import json, tempfile, subprocess, unittest, zipfile
from pathlib import Path
from source_graph import refresh, context
ROOT=Path(__file__).resolve().parents[1]
class Integration(unittest.TestCase):
 def test_graph_handoff_isolation(self):
  with tempfile.TemporaryDirectory() as d:
   base=Path(d); results=[]
   for name in ('alpha','beta'):
    repo=base/name; addon=repo/name; addon.mkdir(parents=True)
    (addon/'__manifest__.py').write_text(repr({'name':name,'depends':[]}))
    subprocess.run(['git','init','-q',str(repo)],check=True)
    subprocess.run(['git','-C',str(repo),'add','.'],check=True)
    subprocess.run(['git','-C',str(repo),'-c','user.name=QA','-c','user.email=qa@example.invalid','commit','-qm','fixture'],check=True)
    db=base/(name+'.sqlite'); self.assertEqual(refresh(repo,db)['status'],'PASS')
    self.assertGreater(refresh(repo,db)['reused'],0)
    ctx=base/(name+'-context'); out=base/(name+'.zip'); cli=['python3',str(ROOT/'bin/max-context')]
    subprocess.run(cli+['init',str(ctx)],check=True,stdout=subprocess.DEVNULL)
    subprocess.run(cli+['handoff',str(ctx),'--repo',str(repo),'--output',str(out)],check=True,stdout=subprocess.DEVNULL)
    subprocess.run(cli+['validate',str(out)],check=True,stdout=subprocess.DEVNULL)
    with zipfile.ZipFile(out) as z:
     self.assertEqual([x[0] for x in json.loads(z.read('SOURCE_INDEX.json'))],[name+'/__manifest__.py'])
     results.append(json.loads(z.read('BASELINE.json'))['commit'])
   self.assertNotEqual(*results)
if __name__=='__main__': unittest.main()
