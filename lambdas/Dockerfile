# One image for the ingest function. Milestone 4 adds the scoring handler to
# the same image and selects it with the Lambda image command.
#
# pyarrow is about 180 MB unpacked and about 58 MB compressed, which is over
# the 50 MB direct-upload limit for a Lambda zip. A container image is the
# packaging the brief allows for that size. The function stays outside a VPC.
#
# boto3 is installed with the package. The Lambda Python runtime also ships
# boto3; pinning it here keeps local tests and the image on the same client.

FROM public.ecr.aws/lambda/python:3.12

COPY pyproject.toml uv.lock README.md ./
COPY src ./src

RUN pip install --no-cache-dir .

CMD ["fraud_risk.ingest.handler.lambda_handler"]
