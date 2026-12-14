import unittest
from router import Model,select
class Routing(unittest.TestCase):
    def setUp(self):
        self.local=Model("local","h3",True,("i2v",),("9:16",),(5,10),quality=.7,speed=.3)
        self.cloud=Model("modal","wan",True,("i2v",),("9:16",),(5,10),quality=.9,speed=.9,cost=.2)
        self.args=dict(mode="i2v",aspect="9:16",seconds=5)
    def test_local_without_cloud_permission(self):
        self.assertEqual(select([self.cloud,self.local],**self.args).name,"h3")
    def test_auto_cloud(self):
        self.assertEqual(select([self.cloud,self.local],**self.args,allow_cloud=True).name,"wan")
    def test_manual_provider(self):
        self.assertEqual(select([self.cloud,self.local],**self.args,provider="local",allow_cloud=True).name,"h3")
    def test_unavailable(self):
        with self.assertRaises(RuntimeError): select([Model("local","h3",False)],**self.args)
    def test_orientation(self):
        with self.assertRaises(RuntimeError): select([self.local],mode="i2v",aspect="16:9",seconds=5)
    def test_duration(self):
        with self.assertRaises(RuntimeError): select([self.local],mode="i2v",aspect="9:16",seconds=12)
    def test_unknown_duration(self):
        with self.assertRaises(RuntimeError): select([Model("local","ltx",True,("i2v",),("9:16",))],**self.args)
if __name__=="__main__": unittest.main()
