# -*- encoding: utf-8 -*-
"""
tests.app.configin module
"""
import os
import platform
import tempfile

import pytest

from keri.app import Configer, openCF
from keri.core import dumps, loads


def test_configer():
    """
    Test Configer class
    """
    # Test Filer with file not dir
    tempDirPath = os.path.join(os.path.sep, "tmp") if platform.system() == "Darwin" else tempfile.gettempdir()
    filepath = os.path.join(os.path.sep, 'usr', 'local', 'var', 'keri', 'cf', 'main', 'conf.json')
    if os.path.exists(filepath):
        os.remove(filepath)

    cfr = Configer()  # defaults
    # assert cfr.path == filepath
    # github runner does not allow /usr/local/var
    assert cfr.path.endswith(os.path.join('keri', 'cf', 'main', 'conf.json'))
    assert cfr.opened
    assert os.path.exists(cfr.path)
    assert cfr.file
    assert not cfr.file.closed
    assert not cfr.file.read()
    assert cfr.human

    # plain json manually
    data = dict(name="habi", oobi="ABCDEFG")
    wmsg = dumps(data)
    assert hasattr(wmsg, "decode")  # bytes
    assert len(wmsg) == cfr.file.write(wmsg)
    assert 0 == cfr.file.seek(0)
    rmsg = cfr.file.read()
    assert rmsg == wmsg
    assert data == loads(rmsg)

     # default is hjson for .human == True
    wdata = dict(name="hope", oobi="abc")
    assert cfr.put(wdata)
    rdata = cfr.get()
    assert rdata == wdata
    assert 0 == cfr.file.seek(0)
    rmsg = cfr.file.read()
    assert rmsg == b'{\n  name: hope\n  oobi: abc\n}'  # hjson

    cfr.close()
    assert not cfr.opened
    assert cfr.file.closed
    # assert cfr.path == filepath
    assert cfr.path.endswith(os.path.join('keri', 'cf', 'main', 'conf.json'))
    assert os.path.exists(cfr.path)
    with pytest.raises(ValueError):
        rdata = cfr.get()

    cfr.reopen(reuse=True)  # reuse True and clear False so don't remake
    assert cfr.opened
    assert not cfr.file.closed
    # assert cfr.path == filepath
    assert cfr.path.endswith(os.path.join('keri', 'cf', 'main', 'conf.json'))
    assert os.path.exists(cfr.path)
    assert (rdata := cfr.get()) == wdata  # not empty

    cfr.reopen()  # reuse False so remake but not clear
    assert cfr.opened
    assert not cfr.file.closed
    # assert cfr.path == filepath
    assert cfr.path.endswith(os.path.join('keri', 'cf', 'main', 'conf.json'))
    assert os.path.exists(cfr.path)
    assert (rdata := cfr.get()) == wdata  # not empty

    cfr.reopen(reuse=True, clear=True)  # clear True so remake even if reuse
    assert cfr.opened
    assert not cfr.file.closed
    # assert cfr.path == filepath
    assert cfr.path.endswith(os.path.join('keri', 'cf', 'main', 'conf.json'))
    assert os.path.exists(cfr.path)
    assert (rdata := cfr.get()) == {}  # empty
    wdata = dict(name="hope", oobi="abc")
    assert cfr.put(wdata)
    rdata = cfr.get()
    assert rdata == wdata

    cfr.reopen(clear=True)  # clear True so remake
    assert cfr.opened
    assert not cfr.file.closed
    # assert cfr.path == filepath
    assert cfr.path.endswith(os.path.join('keri', 'cf', 'main', 'conf.json'))
    assert os.path.exists(cfr.path)
    assert (rdata := cfr.get()) == {}  # empty
    wdata = dict(name="hope", oobi="abc")
    assert cfr.put(wdata)
    rdata = cfr.get()
    assert rdata == wdata

    cfr.close(clear=True)
    assert not os.path.exists(cfr.path)
    with pytest.raises(ValueError):
        rdata = cfr.get()

    # Test with plain json human==False
    cfr = Configer(human=False)
    # assert cfr.path == filepath
    # github runner does not allow /usr/local/var
    assert cfr.path.endswith(os.path.join('keri', 'cf', 'main', 'conf.json'))
    assert cfr.opened
    assert os.path.exists(cfr.path)
    assert cfr.file
    assert not cfr.human
    assert not cfr.file.closed
    assert not cfr.file.read()

    #  .human == False
    wdata = dict(name="hope", oobi="abc")
    assert cfr.put(wdata)
    rdata = cfr.get()
    assert rdata == wdata
    assert 0 == cfr.file.seek(0)
    rmsg = cfr.file.read()
    assert rmsg == b'{\n  "name": "hope",\n  "oobi": "abc"\n}'  # plain json
    cfr.close(clear=True)
    assert not os.path.exists(cfr.path)

    # Test with altPath by using not permitted headDirPath /opt/keri to force Alt
    filepath = os.path.join(os.path.sep, cfr.AltHeadDirPath, cfr.AltTailDirPath, "main", "conf.json")
    if os.path.exists(filepath):
        os.remove(filepath)

    headDirPath = "/root/keri"
    if platform.system() == "Windows":
        headDirPath="C:\\System Volume Information"
    cfr = Configer(headDirPath=headDirPath)
    assert cfr.path.endswith(os.path.join('.keri', 'cf', 'main', 'conf.json'))
    assert cfr.opened
    assert os.path.exists(cfr.path)
    print(cfr.path)
    assert cfr.file
    assert not cfr.file.closed
    assert not cfr.file.read()

    data = dict(name="habi", oobi="ABCDEFG")
    wmsg = dumps(data)
    assert hasattr(wmsg, "decode")  # bytes
    assert len(wmsg) == cfr.file.write(wmsg)
    assert 0 == cfr.file.seek(0)
    rmsg = cfr.file.read()
    assert rmsg == wmsg
    assert data == loads(rmsg)

    wdata = dict(name="hope", oobi="abc")
    assert cfr.put(wdata)
    rdata = cfr.get()
    assert rdata == wdata

    cfr.close()
    assert not cfr.opened
    assert cfr.file.closed
    assert cfr.path.endswith(os.path.join('.keri', 'cf', 'main', 'conf.json'))
    assert os.path.exists(cfr.path)
    with pytest.raises(ValueError):
        rdata = cfr.get()

    cfr.reopen(reuse=True)  # reuse True and clear False so don't remake
    assert cfr.opened
    assert not cfr.file.closed
    assert cfr.path.endswith(os.path.join('.keri', 'cf', 'main', 'conf.json'))
    assert os.path.exists(cfr.path)
    assert (rdata := cfr.get()) == wdata  # not empty

    cfr.reopen()  # reuse False so remake but not clear
    assert cfr.opened
    assert not cfr.file.closed
    assert cfr.path.endswith(os.path.join('.keri', 'cf', 'main', 'conf.json'))
    assert os.path.exists(cfr.path)
    assert (rdata := cfr.get()) == wdata  # not empty

    if platform.system() == "Windows":
        cfr.reopen(reuse=True, clear=True, headDirPath="C:\\System Volume Information")  # clear True so remake even if reuse
    else:
        cfr.reopen(reuse=True, clear=True)
    assert cfr.opened
    assert not cfr.file.closed
    assert cfr.path.endswith(os.path.join('.keri', 'cf', 'main', 'conf.json'))

    assert os.path.exists(cfr.path)
    assert (rdata := cfr.get()) == {}  # empty
    wdata = dict(name="hope", oobi="abc")
    assert cfr.put(wdata)
    rdata = cfr.get()
    assert rdata == wdata

    cfr.reopen(clear=True)  # clear True so remake
    assert cfr.opened
    assert not cfr.file.closed
    assert cfr.path.endswith(os.path.join('.keri', 'cf', 'main', 'conf.json'))
    assert os.path.exists(cfr.path)
    assert (rdata := cfr.get()) == {}  # empty
    wdata = dict(name="hope", oobi="abc")
    assert cfr.put(wdata)
    rdata = cfr.get()
    assert rdata == wdata

    cfr.close(clear=True)
    assert not os.path.exists(cfr.path)
    with pytest.raises(ValueError):
        rdata = cfr.get()

    #test openCF hjson
    with openCF() as cfr:  # default uses json and temp==True
        filepath = os.path.join(tempDirPath, 'keri_cf_2_zu01lb_test', 'keri', 'cf', 'main', 'test.json')
        assert cfr.path.startswith(os.path.join(tempDirPath, 'keri_'))
        assert cfr.path.endswith(os.path.join('_test', 'keri', 'cf', 'main', 'test.json'))
        assert cfr.opened
        assert cfr.human
        assert os.path.exists(cfr.path)
        assert cfr.file
        assert not cfr.file.closed
        wdata = dict(name="hope", oobi="abc")
        assert cfr.put(wdata)
        rdata = cfr.get()
        assert rdata == wdata
    assert not os.path.exists(cfr.path)  # if temp cleans

    #test openCF json
    with openCF(human=False) as cfr:  # default uses json and temp==True
        filepath = os.path.join(tempDirPath,'keri_cf_2_zu01lb_test/keri/cf/main/test.json')
        assert cfr.path.startswith(os.path.join(tempDirPath, 'keri_'))
        assert cfr.path.endswith(os.path.join('_test', 'keri', 'cf', 'main', 'test.json'))
        assert cfr.opened
        assert not cfr.human
        assert os.path.exists(cfr.path)
        assert cfr.file
        assert not cfr.file.closed
        wdata = dict(name="hope", oobi="abc")
        assert cfr.put(wdata)
        rdata = cfr.get()
        assert rdata == wdata
    assert not os.path.exists(cfr.path)  # if temp cleans

    #test openCF mgpk
    with openCF(fext='mgpk') as cfr:  # default uses temp==True
        assert cfr.path.startswith(os.path.join(tempDirPath, 'keri_'))
        assert cfr.path.endswith(os.path.join('_test', 'keri', 'cf', 'main', 'test.mgpk'))
        assert cfr.opened
        assert os.path.exists(cfr.path)
        assert cfr.file
        assert not cfr.file.closed
        wdata = dict(name="hope", oobi="abc")
        assert cfr.put(wdata)
        rdata = cfr.get()
        assert rdata == wdata
    assert not os.path.exists(cfr.path)  # if temp cleans

    # test openCF cbor
    with openCF(fext='cbor') as cfr:  # default uses temp==True
        assert cfr.path.startswith(os.path.join(tempDirPath, 'keri_'))
        assert cfr.path.endswith(os.path.join('_test', 'keri', 'cf', 'main', 'test.cbor'))
        assert cfr.opened
        assert os.path.exists(cfr.path)
        assert cfr.file
        assert not cfr.file.closed
        wdata = dict(name="hope", oobi="abc")
        assert cfr.put(wdata)
        rdata = cfr.get()
        assert rdata == wdata
    assert not os.path.exists(cfr.path)  # if temp cleans

    """Done Test"""


def test_configer_lifecycle():
    """
    Configer opens, closes and clears, which upstream ConfigerDoer did on enter and exit
    """
    cfr0 = Configer(name='test0', temp=True, reopen=False)
    cfr1 = Configer(name='test1', temp=True, reopen=False)
    for cfr in (cfr0, cfr1):
        assert cfr.opened == False
        assert cfr.path == None
        assert cfr.file == None

    for _ in range(2):  # what was closed and cleared can be opened again
        for cfr in (cfr0, cfr1):
            cfr.reopen()
            assert cfr.opened
            assert os.path.join('_test', 'keri', 'cf', 'main') in cfr.path

        # closing one leaves the other open
        cfr0.close(clear=True)
        assert cfr0.opened == False
        assert cfr1.opened == True

        cfr1.close(clear=True)
        for cfr in (cfr0, cfr1):
            assert cfr.opened == False
            assert not os.path.exists(cfr.path)

    # test with filed == True
    cfr0 = Configer(name='test0', temp=True, reopen=False, filed=True)
    cfr1 = Configer(name='test1', temp=True, reopen=False, filed=True)
    for cfr in (cfr0, cfr1):
        assert cfr.opened == False
        assert cfr.path == None
        assert cfr.file == None

    for _ in range(2):  # what was closed and cleared can be opened again
        for cfr in (cfr0, cfr1):
            cfr.reopen()
            assert cfr.opened
            assert os.path.join('_test', 'keri', 'cf', 'main') in cfr.path
            assert cfr.path.endswith(".json")
            assert cfr.file is not None
            assert not cfr.file.closed

        # closing one leaves the other open
        cfr0.close(clear=True)
        assert cfr0.opened == False
        assert cfr1.opened == True

        cfr1.close(clear=True)
        for cfr in (cfr0, cfr1):
            assert cfr.opened == False
            assert not os.path.exists(cfr.path)
            assert cfr.file is None or cfr.file.closed

    """End Test"""


if __name__ == "__main__":
    test_configer()
