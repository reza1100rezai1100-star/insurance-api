from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import json
import time
import uvicorn
import os

app = FastAPI(title="BimeBazar Third-Party Quote API")

# اجازه دادن به دامنه هاست اشتراکی شما برای ارتباط با این API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # در محیط واقعی، آدرس هاست خود را جایگزین * کنید
    allow_methods=["*"],
    allow_headers=["*"],
)

class CarInfo(BaseModel):
    brand: str
    model: str
    year: int

# تنظیمات اجرای سرور MCP
# نکته: Render معمولاً دسترسی به uvx را دارد، اما برای اطمینان از مسیر کامل استفاده می‌کنیم
server_params = StdioServerParameters(
    command="uvx",
    args=["iran-insurance-mcp"]
)

# سیستم کش ساده (برای جلوگیری از Rate Limit بیمه‌بازار)
CACHE_TIME = 300 # ۵ دقیقه
cache = {}

@app.get("/")
def read_root():
    return {"message": "Insurance API is running!"}

@app.post("/api/get-quote")
async def get_quote(car: CarInfo):
    cache_key = f"{car.brand}_{car.model}_{car.year}"
    
    # بررسی کش
    if cache_key in cache:
        cached_data, timestamp = cache[cache_key]
        if time.time() - timestamp < CACHE_TIME:
            return {"status": "success", "source": "cache", "data": cached_data}

    try:
        # اتصال به سرور MCP
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                # ۱. پیدا کردن آیدی خودرو
                vehicle_res = await session.call_tool(
                    "ins_vehicles", 
                    arguments={"query": f"{car.brand} {car.model}"}
                )
                
                vehicles_data = json.loads(vehicle_res.content[0].text)
                
                if not vehicles_data or len(vehicles_data) == 0:
                    raise HTTPException(status_code=404, detail="خودرو یافت نشد. لطفاً نام برند را دقیق‌تر وارد کنید.")
                
                # استخراج آیدی‌ها (برای خودروهای ایرانی معمولاً اولین نتیجه صحیح است)
                brand_id = vehicles_data[0].get('brand_id')
                model_id = vehicles_data[0].get('model_id')

                if not brand_id or not model_id:
                    raise HTTPException(status_code=404, detail="شناسه خودرو یافت نشد.")

                # ۲. استعلام قیمت بیمه شخص ثالث
                quote_res = await session.call_tool(
                    "ins_quote_third_party",
                    arguments={
                        "brand_id": brand_id,
                        "model_id": model_id,
                        "year": car.year,
                    }
                )
                
                quotes_data = json.loads(quote_res.content[0].text)
                
                # ذخیره در کش
                cache[cache_key] = (quotes_data, time.time())
                
                return {"status": "success", "source": "live", "data": quotes_data}

    except Exception as e:
        # در صورت بروز خطا در MCP، خطای واضح‌تری برمی‌گردانیم
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    # Render پورت را به صورت خودکار از متغیر محیطی PORT می‌خواند
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
