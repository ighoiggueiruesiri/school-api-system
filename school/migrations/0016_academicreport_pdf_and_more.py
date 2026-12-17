import school.models.academic.report
import school.models.communication.announcement
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('school', '0015_announcement_pdf_announcement_pdf_name_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='academicreport',
            name='pdf',
            field=models.FileField(blank=True, null=True, storage=school.models.communication.announcement.get_supabase_storage, upload_to=school.models.academic.report.report_pdf_path),
        ),
        migrations.AddField(
            model_name='academicreport',
            name='pdf_name',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AddField(
            model_name='academicreport',
            name='pdf_size',
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name='academicreport',
            name='teacher_comment',
            field=models.TextField(blank=True, default=''),
        ),
    ]
