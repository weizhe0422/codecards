"""Explicit connection for source-gap review. No redirects, proxy or automatic discovery."""
import http.client, ipaddress, json, os, re, socket, ssl, urllib.parse
from pathlib import Path
from discovery import ReviewError as Problem

PRIVATE=[ipaddress.ip_network(s) for s in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','fc00::/7')]

def auth_mode(value):
    if value not in ('bearer','api-key'):
        raise Problem('驗證方式只支援 Bearer Token 或 api-key。')
    return value

def auth_headers(mode,key):
    """Allow only the two supported credential headers. Never retry with another."""
    auth_mode(mode)
    if not isinstance(key,str) or not re.fullmatch(r'[!-~]{0,4096}',key):
        raise Problem('請只輸入金鑰本身，不含空格或標頭前綴。')
    if not key:
        return {}
    if mode=='api-key':
        return {'api-key':key}
    return {'Authorization':'Bearer '+key}

def parse(obj):
    url,model,ca=(obj.get(k,'') for k in ('url','model','ca'))
    if not all(isinstance(s,str) and s==s.strip() and len(s)<=1000 and not re.search(r'[\x00-\x1f\x7f]',s) for s in (url,model,ca)):
        raise Problem('請檢查模型設定欄位及長度。')
    try:
        u=urllib.parse.urlsplit(url)
        if not (url.isascii() and u.scheme in ('https','http') and u.hostname and u.port!=0 and
                u.username is None and not u.fragment and not u.query and u.path.startswith('/') and
                not re.search(r'[\\\s%?#]',u.netloc) and not re.search(r'[\\\s?#]',url)):
            raise ValueError()
    except ValueError:raise Problem('請填寫完整內網 API 路徑，不允許夾帶密碼、查詢字串或空格。') from None
    if not model or len(model)>200:raise Problem('請指定模型名稱。')
    if ca and (not Path(ca).is_absolute() or Path(ca).suffix.lower() not in ('.crt','.pem')):
        raise Problem('CA 請填寫 Ubuntu 主機上 .pem 或 .crt 的絕對路徑。')
    timeout=obj.get('timeout',90)
    if type(timeout)!=int or not 5<=timeout<=600:raise Problem('逾時須為 5 到 600 秒整數。')
    return dict(url=url,model=model,ca=ca,timeout=timeout,http=obj.get('http') is True,
                auth=auth_mode(obj.get('auth','bearer')))

def addresses(u,allow_http):
    try:infos=socket.getaddrinfo(u.hostname,u.port or (443 if u.scheme=='https' else 80),type=socket.SOCK_STREAM)
    except OSError:raise Problem('內網主機名稱無法解析，請檢查 DNS。') from None
    if not infos:raise Problem('沒有內網位址。')
    for family,kind,proto,cname,addr in infos:
        ip=ipaddress.ip_address(addr[0])
        ip=getattr(ip,'ipv4_mapped',None) or ip
        if ip.is_loopback:continue
        if not any(ip in net for net in PRIVATE):raise Problem('只允許本機、RFC1918 私有網段或 IPv6 ULA，已停止傳送。')
        if u.scheme=='http' and not allow_http:raise Problem('跨主機請使用 HTTPS，或明確勾選內網明文 HTTP。')
    return infos

def connect(infos,timeout):
    for family,kind,proto,cname,addr in infos:
        sock=socket.socket(family,kind,proto)
        try:
            sock.settimeout(timeout);sock.connect(addr)
            return sock
        except OSError:sock.close()
    raise Problem('連線失敗，請確認內網主機、Port 與服務。')

def ask(cfg,key,system,data,*,retrieval=False):
    headers={'Content-Type':'application/json','Accept':'application/json'}
    headers.update(auth_headers(cfg.get('auth','bearer'),key))
    u=urllib.parse.urlsplit(cfg['url'])
    infos=addresses(u,cfg['http'])
    payload=dict(model=cfg['model'],messages=[dict(role='system',content=system),
        dict(role='user',content=json.dumps(data,ensure_ascii=False))])
    if retrieval:payload.update(temperature=0,max_tokens=160)
    buf=json.dumps(payload,ensure_ascii=False).encode()
    if len(buf)>64000:raise Problem('片段過大，未送出，請人工核對。')
    con=http.client.HTTPConnection(u.hostname,u.port or (443 if u.scheme=='https' else 80),timeout=cfg['timeout'])
    try:
        # Pin the checked address, retain hostname for TLS and HTTP.
        ctx=ssl.create_default_context(cafile=cfg['ca'] or None) if u.scheme=='https' else None
        con.sock=connect(infos,cfg['timeout'])
        if ctx:con.sock=ctx.wrap_socket(con.sock,server_hostname=u.hostname)
        con.request('POST',u.path,buf,headers)
        r=con.getresponse()
        if r.status in (401,403):raise Problem('模型回覆 HTTP '+str(r.status)+'。請確認驗證方式、金鑰及模型權限。')
        if r.status!=200:raise Problem('模型回覆 HTTP '+str(r.status)+'。請確認 API 路徑、權限及模型。不跟隨重新導向。')
        body=r.read(262145)
        if len(body)>262144:raise Problem('模型回覆過長。')
        content=json.loads(body)['choices'][0]['message']['content']
        if not isinstance(content,str):raise ValueError()
        content=content.strip()
        fenced=re.fullmatch(r'```(?:json)?\s*(.*?)\s*```',content,re.I|re.S)
        result=json.loads(fenced[1] if fenced else content)
        if not isinstance(result,dict):raise ValueError()
        return result
    except Problem:raise
    except (TimeoutError,socket.timeout):raise Problem('模型逾時，可調高設定後重試。') from None
    except (ssl.SSLError,FileNotFoundError,PermissionError):raise Problem('請檢查 HTTPS 憑證、主機名稱和 CA 檔案。') from None
    except (OSError,http.client.HTTPException):raise Problem('模型連線中斷或網路錯誤。') from None
    except (KeyError,ValueError,TypeError,IndexError,RecursionError):raise Problem('需 OpenAI 相容 Chat Completions，且 message.content 應為 JSON 物件。') from None
    finally:con.close()
