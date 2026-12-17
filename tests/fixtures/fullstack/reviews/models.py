from django.db import models


class Review(models.Model):
    body = models.TextField()
    rating = models.IntegerField()
    reply_to = models.ForeignKey("self", null=True, on_delete=models.CASCADE)
    tags = models.ManyToManyField("Tag")


class Tag(models.Model):
    label = models.CharField(max_length=30, db_column="tag_label")

    class Meta:
        db_table = "review_tags"
