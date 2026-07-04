// demo/app.js
const logTypes = [
  "INFO: Database connection established successfully.",
  "INFO: Cache warmed up. 124 keys loaded.",
  "SUCCESS: Processed payment transaction #73841 for $49.99.",
  "WARNING: CPU usage is at 78% on container instance.",
  "ERROR: Failed to connect to payment-gateway: Timeout after 5000ms.",
  "ERROR: Redis connection lost. Retrying in 2s...",
  "SUCCESS: User authentication token generated for user_id=9483."
];

console.log("Starting Demo Logger Service...");

setInterval(() => {
  const randomIndex = Math.floor(Math.random() * logTypes.length);
  const timestamp = new Date().toISOString();
  console.log(`[${timestamp}] ${logTypes[randomIndex]}`);
}, 5000); // Logs every 5 seconds
