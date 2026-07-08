import os
from fastapi import FastAPI, UploadFile, File, HTTPException
from supabase import create_client, Client
from openai import OpenAI
import json

app = FastAPI(title="AI Yasser Accountant Backend")

# تهيئة الاتصال بـ Supabase من خلال المتغيرات البيئية (ستُضبط في السيرفر لاحقاً)
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# التحقق من وجود المتغيرات الأساسية للتشغيل
if not SUPABASE_URL or not SUPABASE_KEY:
    print("تحذير: متغيرات Supabase غير مضبوطة بعد.")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY) if SUPABASE_URL and SUPABASE_KEY else None
openai_client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None

@app.get("/")
def read_root():
    return {"message": "AI Yasser Accountant Backend Is Running Successfully!"}

@app.post("/upload-document/")
async def upload_document(file: UploadFile = File(...)):
    """
    نقطة الوصول الرئيسية التي سيستخدمها تطبيق الأندرويد لرفع الفواتير والمستندات
    """
    if not supabase or not openai_client:
        raise HTTPException(status_code=500, detail="إعدادات السيرفر غير مكتملة (Supabase أو OpenAI Key ناقص)")
        
    try:
        # 1. قراءة محتوى الملف المرفوع
        file_bytes = await file.read()
        
        # 2. رفع الملف إلى Storage في Supabase للاحتفاظ بنسخة منه
        # ملاحظة: يجب إنشاء bucket باسم 'documents' في Supabase لاحقاً
        bucket_name = "documents"
        file_path = f"uploaded_{file.filename}"
        
        # رفع الملف
        supabase.storage.from_(bucket_name).upload(
            path=file_path,
            file=file_bytes,
            file_options={"content-type": file.content_type}
        )
        
        # الحصول على الرابط العام للملف
        file_url = supabase.storage.from_(bucket_name).get_public_url(file_path)
        
        # 3. إرسال الملف إلى OpenAI (GPT-4o) لتحليله محاسبياً
        # نستخدم البرومبت المحاسبي المخصص لضمان استخراج البيانات بدقة عالية
        response = openai_client.chat.completions.create(
            model="gpt-4o",
            response_format={"type": "json_object"},
            messages=[
                {
                    "role": "system",
                    "content": (
                        "أنت نظام ذكاء اصطناعي محاسبي خبير محترف ومساعد للمحاسب ياسر. "
                        "مهمتك هي تحليل المستند المرسل إليك (سواء كان نصاً أو فاتورة أو تفاصيل حركة) "
                        "واستخراج البيانات بدقة محاسبية تامة وتحويلها إلى صيغة JSON حصراً بالبنية التالية:\n"
                        "{\n"
                        "  \"contact_name\": \"اسم العميل أو المورد هنا أو null\",\n"
                        "  \"contact_type\": \"client أو supplier أو null\",\n"
                        "  \"invoice_number\": \"رقم الفاتورة أو null\",\n"
                        "  \"total_amount\": إجمالي الفاتورة كرقم,\n"
                        "  \"tax_amount\": قيمة الضريبة كرقم إن وجدت أو 0,\n"
                        "  \"items\": [\n"
                        "    {\"product_name\": \"اسم المنتج\", \"quantity\": الكمية, \"unit_price\": سعر الوحدة, \"total_price\": الإجمالي}\n"
                        "  ],\n"
                        "  \"description\": \"شرح القيد اليومي المقترح بشكل احترافي\"\n"
                        "}"
                    )
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "قم بتحليل هذا المستند المحاسبي المستلم واستخرج البيانات المطلوبة بدقة بالغة:"},
                        {"type": "image_url", "image_url": {"url": file_url}}
                    ]
                }
            ]
        )
        
        # 4. معالجة نتيجة الذكاء الاصطناعي وحفظها في قاعدة البيانات
        ai_result = json.loads(response.choices[0].message.content)
        
        # أ) تسجيل جهة الاتصال (العميل أو المورد) إذا لم يكن موجوداً
        contact_id = None
        if ai_result.get("contact_name"):
            # البحث عن جهة الاتصال الحالية
            existing = supabase.table("contacts").select("id").eq("name", ai_result["contact_name"]).execute()
            if existing.data:
                contact_id = existing.data[0]["id"]
            else:
                # إنشاء جهة اتصال جديدة
                new_contact = supabase.table("contacts").insert({
                    "name": ai_result["contact_name"],
                    "contact_type": ai_result.get("contact_type", "client")
                }).execute()
                if new_contact.data:
                    contact_id = new_contact.data[0]["id"]
        
        # ب) إدخال الفاتورة الأساسية
        invoice_data = {
            "contact_id": contact_id,
            "invoice_number": ai_result.get("invoice_number"),
            "total_amount": ai_result.get("total_amount", 0),
            "tax_amount": ai_result.get("tax_amount", 0),
            "file_url": file_url,
            "ai_status": "completed"
        }
        inserted_invoice = supabase.table("invoices").insert(invoice_data).execute()
        
        if inserted_invoice.data:
            invoice_id = inserted_invoice.data[0]["id"]
            
            # ج) إدخال تفاصيل المنتجات (Items)
            for item in ai_result.get("items", []):
                supabase.table("invoice_items").insert({
                    "invoice_id": invoice_id,
                    "product_name": item.get("product_name"),
                    "quantity": item.get("quantity", 1),
                    "unit_price": item.get("unit_price", 0),
                    "total_price": item.get("total_price", 0)
                }).execute()
                
            # د) توليد قيد اليومية المقترح تلقائياً
            supabase.table("journal_entries").insert({
                "description": ai_result.get("description", f"قيد تلقائي للفاتورة رقم {ai_result.get('invoice_number')}"),
                "debit": ai_result.get("total_amount", 0),
                "credit": ai_result.get("total_amount", 0)
            }).execute()
            
        return {"status": "success", "message": "تم معالجة الفاتورة وتوليد القيود بنجاح", "data": ai_result}
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"حدث خطأ أثناء معالجة المستند: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
