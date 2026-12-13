output "app_url" {
  value       = "http://${aws_instance.app.public_ip}:8501"
  description = "Streamlit UI (ready about 5 minutes after apply, once the container build finishes)."
}

output "instance_id" {
  value = aws_instance.app.id
}

output "db_endpoint" {
  value = aws_db_instance.postgres.address
}
