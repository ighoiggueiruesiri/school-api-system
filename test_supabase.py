from django.conf import settings
print("URL:", settings.SUPABASE_URL)
print("Key set:", bool(settings.SUPABASE_KEY), "| starts with:", settings.SUPABASE_KEY[:10])
print("Bucket:", settings.SUPABASE_MEDIA_BUCKET)

from django.core.files.storage import storages
from django.core.files.base import ContentFile

s = storages["supabase"]
f = ContentFile(b"%PDF-1.4 test")
f.content_type = "application/pdf"
name = s.save("announcements/test.pdf", f)
print("saved:", name)
s.delete(name)
print("deleted OK")