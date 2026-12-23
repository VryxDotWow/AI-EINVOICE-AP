"""Automatic responsive viewport fitting for the VRYX AP dashboard."""
from __future__ import annotations
from flask import Flask

_SCREEN_FIT_CSS = r"""
<style id="vryx-auto-screen-fit">
html,body{width:100%;min-height:100%;margin:0}*{box-sizing:border-box}
body{overflow-x:hidden}.app{width:100%;max-width:none;margin:0;min-height:100vh;min-height:100dvh}
.head{grid-template-columns:clamp(125px,16vw,205px) minmax(0,1fr) clamp(105px,25vw,330px)}
.heading{min-width:0}.heading h1{font-size:clamp(18px,2.25vw,32px);line-height:1.08;white-space:normal;overflow-wrap:anywhere}
.heading p{font-size:clamp(9px,.95vw,14px);line-height:1.2;white-space:normal;overflow-wrap:anywhere}
.body{grid-template-columns:clamp(136px,15vw,188px) minmax(0,1fr);min-width:0}.content{min-width:0;min-height:0}
@media(max-height:820px) and (min-width:701px){
.head{height:clamp(62px,10vh,88px);grid-template-columns:clamp(115px,15vw,180px) minmax(0,1fr) clamp(90px,21vw,260px)}
.brand b{font-size:clamp(17px,1.7vw,23px)}.laurel{font-size:clamp(24px,2.8vw,36px)}
.hero{height:100%;max-height:72px}.robot-img{height:100%;max-height:72px;width:auto}
.storage-remark{margin:3px 8px;padding:4px 8px;font-size:clamp(8px,.72vw,10px)}
.side{padding:5px 6px}.nav button{height:clamp(30px,4.5vh,38px);margin:1px 0;padding:4px 7px;font-size:clamp(10px,.9vw,12px)}
.stat{height:clamp(54px,8.8vh,72px);padding:5px 7px;gap:6px}.ico{width:34px;font-size:25px}
.value{font-size:clamp(16px,1.7vw,21px)}.panel{padding:6px 8px}.title{font-size:13px;margin-bottom:6px}
.upload{min-height:84px;padding:7px}.queue{max-height:120px}.chart{height:112px}
.donut{width:98px;height:98px}.donut:after{inset:13px}.bars{height:112px}}
@media(max-height:680px) and (min-width:701px){
.head{height:56px;padding:3px 8px}.heading h1{font-size:clamp(16px,1.8vw,22px);margin-bottom:2px}
.heading p{font-size:9px}.brand b{font-size:16px}.brand small{font-size:11px}.laurel{font-size:22px}
.hero{max-height:50px}.storage-remark{max-height:20px;padding:2px 6px;margin:1px 6px 2px;overflow:hidden}
.nav button{height:29px;min-height:28px;font-size:10px}.content{padding:4px}
.stats,.approval-stats{gap:5px;margin-bottom:5px}.panel{padding:5px 6px}.title{font-size:12px;margin-bottom:4px}
.upload{min-height:68px}.chart{height:90px}.donut{width:78px;height:78px}.donut:after{inset:11px}.bars{height:90px}}
@media(max-width:900px) and (min-width:701px){
.head{grid-template-columns:112px minmax(0,1fr) 90px}.body{grid-template-columns:128px minmax(0,1fr)}.hero .skyline{display:none}}
@media(max-width:700px){
.app{width:100%;min-height:100dvh;height:auto}.head{height:auto;grid-template-columns:1fr auto}
.body{display:block}.side{border-right:0;border-bottom:1px solid var(--g)}
.nav{display:flex;overflow-x:auto}.nav button{width:auto;min-width:max-content}
.city,.foot{display:none}.content{height:auto;overflow:visible}}
</style>
"""

def install_screen_fit(app: Flask) -> None:
    """Automatically add responsive layout CSS to each dashboard HTML response."""
    if app.extensions.get("vryx_auto_screen_fit_installed"):
        return

    @app.after_request
    def _inject_vryx_screen_fit(response):
        # Do not consume streamed or direct-passthrough responses. Werkzeug
        # intentionally forbids get_data() on those responses; doing so raises
        # RuntimeError and turns otherwise successful GET requests into 500s.
        if (
            response.status_code == 200
            and response.mimetype == "text/html"
            and not response.direct_passthrough
            and not response.is_streamed
        ):
            try:
                body = response.get_data(as_text=True)
                if 'id="vryx-auto-screen-fit"' not in body:
                    lower = body.lower()
                    index = lower.find("</head>")
                    if index >= 0:
                        body = body[:index] + _SCREEN_FIT_CSS + body[index:]
                        response.set_data(body)
            except (RuntimeError, UnicodeDecodeError):
                app.logger.exception("Could not apply automatic VRYX screen fit.")
        return response

    app.extensions["vryx_auto_screen_fit_installed"] = True
