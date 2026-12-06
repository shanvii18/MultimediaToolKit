# Without Docker: `python -m moto.server -p 4566`. moto cannot run Lambda code (that needs Docker), so the
# queue is consumed by `python -m app.worker.thumbnails` instead of the function.
localstack          = true
localstack_endpoint = "http://127.0.0.1:4566"
create_lambda       = false
