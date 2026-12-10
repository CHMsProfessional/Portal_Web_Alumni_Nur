from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("Content", "0025_asistente_foundry")]
    operations = [
        migrations.AddField(model_name="turnoasistente", name="acciones", field=models.JSONField(default=list)),
        migrations.AddField(model_name="turnoasistente", name="agente", field=models.CharField(max_length=255, default="")),
    ]
