from reviews.models import Review


def recent_reviews():
    return Review.objects.filter(rating__gte=4).order_by("-id")


def post_review(body: str, rating: int):
    return Review.objects.create(body=body, rating=rating)
