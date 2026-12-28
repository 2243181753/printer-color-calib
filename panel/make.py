from pathlib import Path
s=next(Path('../../outputs').glob('*.command')).read_text().split('def authorize(')[0]
s=s.replace("    ip=ipaddress", """    if 'target' in d:
        require(d['target'].startswith(('ipp://','ipps://','ippusb://','dnssd://')),'设备连接类型无效。')
    else: check_ip(d)
    ip=None
    #""").replace("    require(ip.is_private","    require(re.fullmatch(r'[\\w .+()（）-]{1,48}',d['title']),'名称允许 1 至 48 个汉字、字母、数字、空格或 . + ( ) _ -')\n    return make_table(d['spec'])\n\ndef check_ip(d):\n    ip=ipaddress.IPv4Address(d['ip'])\n    require(ip.is_private")
s=s[:s.index("    require(re.fullmatch",s.index('def check_ip'))]+s[s.index('def uri'):]
s=s.replace("def uri(d): return ","def uri(d): return d['target'] if 'target' in d else ").replace("def label(d): return ","def label(d): return d['title'] if d.get('v')==2 else ").replace("print('已跳过无法核实身份的记录',p.name)","continue")
s=s.replace('    ip=None\n    #.IPv4Address(d[\'ip\'])\n','')
s=s.replace("status.split()[-1:]==[uri(d)]","status.strip().endswith(' '+uri(d))")
s=s.replace("r,b=map(float,spec['peaks'])","values=list(map(float,spec['peaks']))\n        if len(values)==2: values.insert(1,0.0)\n        r,g,b=values").replace("for x in (r,b)","for x in (r,g,b)").replace("channel(r),list(range(256)),channel(b)","channel(r),channel(g),channel(b)")
Path('helper.py').write_text(s+Path('backend').read_text())
