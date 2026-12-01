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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_methods=["*"],
    allow_headers=["*"],
)

class CarInfo(BaseModel):
    brand: str
    model: str
    year: int

# اصلاح مهم: به جای uvx از دستور مستقیم پکیج استفاده می‌کنیم
server_params = StdioServerParameters(
    command="iran-insurance-mcp",
    args=[]
)

CACHE_TIME = 300
cache = {}

@app.get("/")
def read_root():
    return {"message": "Insurance API is running!"}

@app.post("/api/get-quote")
async def get_quote(car: CarInfo):
    cache_key = f"{car.brand}_{car.model}_{car.year}"
    
    if cache_key in cache:
        cached_data, timestamp = cache[cache_key]
        if time.time() - timestamp < CACHE_TIME:
            return {"status": "success", "source": "cache", "data": cached_data}

    try:
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                # جستجوی خودرو
                vehicle_res = await session.call_tool(
                    "ins_vehicles", 
                    arguments={"query": f"{car.brand} {car.model}"}
                )
                
                try:
                    vehicles_data = json.loads(vehicle_res.content[0].text)
                except json.JSONDecodeError:
                    raise HTTPException(status_code=500, detail="خطا در پردازش پاسخ جستجوی خودرو از MCP")
                
                brand_id = None
                model_id = None
                
                # پردازش هوشمند خروجی (ممکن است لیست یا دیکشنری باشد)
                if isinstance(vehicles_data, list) and len(vehicles_data) > 0:
                    brand_id = vehicles_data[0].get('brand_id')
                    model_id = vehicles_data[0].get('model_id')
                elif isinstance(vehicles_data, dict):
                    brand_id = vehicles_data.get('brand_id')
                    model_id = vehicles_data.get('model_id')
                    if not brand_id and 'data' in vehicles_data and len(vehicles_data['data']) > 0:
                         brand_id = vehicles_data['data'][0].get('brand_id')
                         model_id = vehicles_data['data'][0].get('model_id')

                if not brand_id or not model_id:
                    # اگر خودرو پیدا نشد، یک پیام خطای واضح برمی‌گردانیم
                    raise HTTPException(status_code=404, detail="خودرو یافت نشد. لطفاً برند (مثل Peugeot) یا مدل (مثل 206) را دقیق‌تر وارد کنید.")

                # استعلام قیمت
                quote_res = await session.call_tool(
                    "ins_quote_third_party",
                    arguments={
                        "brand_id": brand_id,
                        "model_id": model_id,
                        "year": car.year,
                    }
                )
                
                quotes_data = json.loads(quote_res.content[0].text)
                cache[cache_key] = (quotes_data, time.time())
                
                return {"status": "success", "source": "live", "data": quotes_data}

    except Exception as e:
        print("Error:", str(e))
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
