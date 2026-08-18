"""家電コンシェルジュ用の構造化・最新製品カタログサーバー。"""
from __future__ import annotations
import concurrent.futures, email.utils, html, json, os, re, threading, time, webbrowser
import xml.etree.ElementTree as ET
from datetime import timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote_plus
from urllib.request import Request, urlopen

APP_DIR=Path(__file__).resolve().parent; CACHE_FILE=Path(os.environ.get("KADEN_CACHE_FILE",APP_DIR/"latest_catalog_cache.json")); PORT=int(os.environ.get("PORT","8765"))
CATEGORIES={
 "refrigerator":{"query":"冷蔵庫","terms":("冷蔵庫","冷凍冷蔵庫"),"specs":((r"(\d{3,4})\s*L","容量","L"),(r"幅\s*(\d{2,3}(?:\.\d+)?)\s*cm","幅","cm"))},
 "washer":{"query":"洗濯機","terms":("洗濯機","ドラム式","ビートウォッシュ"),"specs":((r"洗濯(?:・脱水)?容量\s*(\d+(?:\.\d+)?)\s*kg","洗濯容量","kg"),(r"乾燥容量\s*(\d+(?:\.\d+)?)\s*kg","乾燥容量","kg"))},
 "aircon":{"query":"エアコン","terms":("エアコン","ルームエアコン","霧ヶ峰"),"specs":((r"(\d{1,2})\s*畳","畳数","畳"),)},
 "vacuum":{"query":"掃除機","terms":("掃除機","クリーナー","コードレス"),"specs":((r"(\d+(?:\.\d+)?)\s*kg","質量","kg"),(r"最長\s*(\d+)\s*分","運転時間","分"))},
 "rice":{"query":"炊飯器","terms":("炊飯器","炊飯ジャー","炎舞炊き","ご泡火炊き"),"specs":((r"(\d+(?:\.\d+)?)\s*合","炊飯容量","合"),)},
 "microwave":{"query":"オーブンレンジ","terms":("レンジ","ヘルシオ","ビストロ"),"specs":((r"(\d{2})\s*L","庫内容量","L"),(r"(\d{3})\s*℃","最高温度","℃"))},
 "coffee":{"query":"コーヒーメーカー","terms":("コーヒーメーカー","全自動コーヒー","エスプレッソ"),"specs":((r"(\d+)\s*杯","カップ数","杯"),(r"(\d{3,4})\s*ml","容量","ml"))},
 "cooker":{"query":"自動調理鍋 電気圧力鍋","terms":("自動調理鍋","電気圧力鍋","ホットクック"),"specs":((r"(\d(?:\.\d)?)\s*L","容量","L"),)},
 "soda":{"query":"炭酸水メーカー","terms":("炭酸水メーカー","ソーダメーカー","ソーダストリーム"),"specs":()},
 "tv":{"query":"テレビ 4K","terms":("テレビ","BRAVIA","VIERA","REGZA"),"specs":((r"(\d{2,3})\s*(?:V型|型)","画面","型"),)},
 "dryer":{"query":"ヘアドライヤー","terms":("ドライヤー","ナノケア","ヘアードライヤー"),"specs":((r"(\d+(?:\.\d+)?)\s*(?:m³|㎥)/分","風量","㎥/分"),)},
 "soundbar":{"query":"サウンドバー","terms":("サウンドバー","ホームシアター","BRAVIA Theatre"),"specs":((r"(\d(?:\.\d)?)\s*ch","チャンネル","ch"),(r"(\d{2,4})\s*W","出力","W"))},
 "computer":{"query":"ノートパソコン","terms":("ノートパソコン","ノートPC","OmniBook"),"specs":((r"(\d{2}(?:\.\d)?)\s*型","画面","型"),)},
 "earbuds":{"query":"完全ワイヤレスイヤホン","terms":("イヤホン","完全ワイヤレス","ノイズキャンセリング"),"specs":()},
 "mixer":{"query":"ミキサー ブレンダー","terms":("ミキサー","ブレンダー","スムージー"),"specs":((r"(\d+(?:\.\d+)?)\s*L","容量","L"),(r"(\d{3,4})\s*ml","容量","ml"))}}
OFFICIAL=("Panasonic","パナソニック","日立","三菱電機","シャープ","東芝","象印","タイガー","ダイキン","富士通ゼネラル","Sony","ソニー","HP","クイジナート","Cuisinart","アイリスオーヤマ","ReFa","ソーダストリーム","Dyson","SharkNinja")
MAKERS={"Panasonic":("Panasonic","パナソニック"),"ソニー":("ソニー","Sony","BRAVIA"),"HP":("HP ","OmniBook"),"クイジナート":("クイジナート","Cuisinart"),"アイリスオーヤマ":("アイリスオーヤマ","IRIS OHYAMA"),"ReFa":("ReFa","リファ"),"ドリンクメイト":("ドリンクメイト","Drinkmate"),"ソーダストリーム":("ソーダストリーム","SodaStream"),"デロンギ":("デロンギ","DeLonghi"),"日立":("日立","HITACHI"),"三菱電機":("三菱電機","霧ヶ峰"),"シャープ":("シャープ","SHARP","ヘルシオ"),"東芝":("東芝","TOSHIBA"),"象印":("象印","ZOJIRUSHI","炎舞炊き"),"タイガー":("タイガー","TIGER","ご泡火炊き"),"ダイキン":("ダイキン","DAIKIN"),"富士通ゼネラル":("富士通ゼネラル",),"Dyson":("Dyson","ダイソン"),"Shark":("Shark","シャーク")}
MODEL_RE=re.compile(r"(?<![A-Z0-9])(?:[A-Z]{1,6}[-‐][A-Z0-9][A-Z0-9-]{1,18}|[A-Z]{1,4}\d[A-Z0-9-]{2,15})(?![A-Z0-9])",re.I)

def clean(v): return re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>","",v or ""))).strip()
def maker_of(text):
 lower=text.lower()
 for maker,aliases in MAKERS.items():
  if any(a.lower() in lower for a in aliases): return maker
 return "メーカー要確認"
def specs_of(category,text):
 found={}
 for pattern,label,unit in CATEGORIES[category]["specs"]:
  match=re.search(pattern,text,re.I)
  if match: found[label]=match.group(1)+unit
 return found
def published(item):
 try:
  dt=email.utils.parsedate_to_datetime(item.findtext("pubDate") or "").astimezone(timezone.utc); return dt.date().isoformat(),int(dt.timestamp())
 except (TypeError,ValueError): return None,0

def fetch_news(category):
 config=CATEGORIES[category]; query=f'{config["query"]} (新製品 OR 新発売 OR 発表 OR 発売) when:1095d'
 url="https://news.google.com/rss/search?q="+quote_plus(query)+"&hl=ja&gl=JP&ceid=JP:ja"
 root=ET.fromstring(urlopen(Request(url,headers={"User-Agent":"Mozilla/5.0 Chrome/124"}),timeout=15).read())
 results=[]; seen=set()
 for item in root.findall("./channel/item"):
  title=clean(item.findtext("title")); description=clean(item.findtext("description")); combined=title+" "+description
  if not any(term.lower() in combined.lower() for term in config["terms"]): continue
  models=list(dict.fromkeys(m.upper().replace("‐","-") for m in MODEL_RE.findall(combined) if re.search(r"\d",m)))[:3]
  if not models: continue
  model=models[0]; maker=maker_of(combined); identity=(maker,model)
  if identity in seen: continue
  seen.add(identity); source_node=item.find("source"); source=clean(source_node.text if source_node is not None else "最新製品ニュース")
  source_url=source_node.attrib.get("url","") if source_node is not None else ""; official=any(n.lower() in source.lower() for n in OFFICIAL)
  date,epoch=published(item); specs=specs_of(category,combined); price_match=re.search(r"((?:\d{1,3},)*\d{3,})\s*円",combined); price=(price_match.group(1)+"円") if price_match else None; confidence=min(100,55+(20 if official else 0)+(10 if maker!="メーカー要確認" else 0)+(10 if specs else 0)+(5 if date else 0))
  display=f"{maker} {model}" if maker!="メーカー要確認" else model
  if price: specs["掲載価格"]=price
  results.append({"key":re.sub(r"\W","",maker+model).lower(),"name":display,"maker":maker,"model":model,"description":f"{title[:110]}。取得情報を診断条件と照合した最新機種候補です。","tags":["最新機種",date[:4]+"年" if date else "発売時期確認","公式発表" if official else "製品ニュース"],"url":(item.findtext("link") or "").strip(),"officialUrl":source_url if official else "","source":source,"sourceType":"official" if official else "news","publishedAt":date,"status":"発売済み／予定を要確認","specs":specs,"price":price,"confidence":confidence,"epoch":epoch})
 results.sort(key=lambda x:(x["sourceType"]=="official",x["confidence"],x["epoch"]),reverse=True); return results[:50]

def read_cache():
 try:return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
 except (OSError,ValueError):return {"categories":{}}
def refresh(force=False):
 cached=read_cache()
 if not force and cached.get("schemaVersion")==6 and cached.get("updatedAtEpoch",0)>time.time()-86400: cached["cache"]=True; return cached
 categories={}; errors=[]
 with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
  jobs={pool.submit(fetch_news,c):c for c in CATEGORIES}
  for future in concurrent.futures.as_completed(jobs):
   c=jobs[future]
   try:
    products=future.result()
    if products: categories[c]=products
    else: errors.append(c+": 型番を確認できる候補なし")
   except Exception as exc: errors.append(c+": "+type(exc).__name__)
 if not categories and cached.get("categories"): cached.update({"stale":True,"errors":errors}); return cached
 data={"schemaVersion":6,"updatedAt":time.strftime("%Y-%m-%d %H:%M:%S"),"updatedAtEpoch":int(time.time()),"categories":categories,"errors":errors,"cache":False}; CACHE_FILE.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8"); return data

class Handler(SimpleHTTPRequestHandler):
 def do_GET(self):
  from urllib.parse import urlparse
  parsed=urlparse(self.path)
  if parsed.path=="/health":
   raw=b'{"status":"ok"}'; self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(raw))); self.end_headers(); self.wfile.write(raw); return
  if parsed.path=="/api/latest":
   try:payload,status=refresh(parse_qs(parsed.query).get("refresh")==["1"]),200
   except Exception as exc:payload,status={"error":str(exc),"categories":{}},502
   raw=json.dumps(payload,ensure_ascii=False).encode("utf-8"); self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("Cache-Control","no-store"); self.send_header("Content-Length",str(len(raw))); self.end_headers(); self.wfile.write(raw); return
  super().do_GET()
 def log_message(self,fmt,*args):print("[家電コンシェルジュ]",fmt%args)
if __name__=="__main__":
 os.chdir(APP_DIR); host=os.environ.get("HOST","0.0.0.0"); server=ThreadingHTTPServer((host,PORT),Handler); local_url=f"http://127.0.0.1:{PORT}/index.html"; print("起動しました:",local_url)
 if os.environ.get("OPEN_BROWSER","1")=="1" and not os.environ.get("RENDER"): threading.Timer(.8,lambda:webbrowser.open(local_url)).start()
 try:server.serve_forever()
 except KeyboardInterrupt:pass
