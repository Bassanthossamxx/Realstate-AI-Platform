from django.db import migrations
from django.contrib.postgres.operations import TrigramExtension, UnaccentExtension

class Migration(migrations.Migration):

    dependencies = [
        ('systems', '0004_chatmessage_is_deleted_chatsession_source_and_more'),
    ]

    operations = [
        TrigramExtension(),
        UnaccentExtension(),
    ]
