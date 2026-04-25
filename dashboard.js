document.addEventListener('DOMContentLoaded', function() {
    // Fetch chart data from API
    fetch('/api/chart_data')
        .then(response => response.json())
        .then(data => {
            const ctx = document.getElementById('emissionsChart').getContext('2d');
            new Chart(ctx, {
                type: 'bar',
                data: {
                    labels: data.labels,
                    datasets: data.datasets
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { labels: { color: '#cbd5e1' } },
                        title: { display: true, text: 'Daily CO₂e Emissions (kg)', color: '#f1f5f9' }
                    },
                    scales: {
                        x: { stacked: true, ticks: { color: '#94a3b8' }, grid: { color: '#334155' } },
                        y: { stacked: true, ticks: { color: '#94a3b8' }, grid: { color: '#334155' } }
                    }
                }
            });
        });

    // Fetch offset projects and populate select
    fetch('/api/offset_projects')
        .then(response => response.json())
        .then(projects => {
            const select = document.getElementById('projectSelect');
            if (select) {
                projects.forEach(p => {
                    const option = document.createElement('option');
                    option.value = p.price_per_ton;
                    option.textContent = `${p.name} (${p.location}) – $${p.price_per_ton}/ton`;
                    select.appendChild(option);
                });
            }
        });
});