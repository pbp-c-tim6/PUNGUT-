(() => {
  const indonesiaCenter = [-2.5, 118];
  const openStreetMapUrl = 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png';
  const openStreetMapAttribution =
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

  const parseCoordinate = (value) => {
    if (value === null || value === undefined || value.trim() === '') {
      return null;
    }
    const coordinate = Number(value);
    return Number.isFinite(coordinate) ? coordinate : null;
  };

  const isValidPoint = (latitude, longitude) => (
    latitude !== null
    && longitude !== null
    && latitude >= -90
    && latitude <= 90
    && longitude >= -180
    && longitude <= 180
  );

  const formatPoint = (latitude, longitude) => (
    `Latitude ${latitude.toFixed(6)} · Longitude ${longitude.toFixed(6)}`
  );

  const showMapError = (element) => {
    const message = document.createElement('p');
    message.className = 'event-map-load-error';
    message.textContent = 'Peta tidak dapat dimuat. Periksa koneksi lalu muat ulang halaman.';
    element.replaceChildren(message);
  };

  document.querySelectorAll('[data-map-role]').forEach((element) => {
    if (!window.L) {
      showMapError(element);
      return;
    }

    const role = element.dataset.mapRole;
    const latitude = parseCoordinate(element.dataset.latitude);
    const longitude = parseCoordinate(element.dataset.longitude);
    const hasPoint = isValidPoint(latitude, longitude);
    const map = window.L.map(element, {
      scrollWheelZoom: false,
    }).setView(
      hasPoint ? [latitude, longitude] : indonesiaCenter,
      hasPoint ? 14 : 5,
    );

    window.L.tileLayer(openStreetMapUrl, {
      attribution: openStreetMapAttribution,
      maxZoom: 19,
    }).addTo(map);

    if (role === 'display') {
      if (hasPoint) {
        window.L.marker([latitude, longitude]).addTo(map);
      }
      element._pungutMap = map;
      return;
    }

    if (role !== 'picker') {
      return;
    }

    const latitudeInput = document.getElementById(element.dataset.latInput);
    const longitudeInput = document.getElementById(element.dataset.lonInput);
    const status = document.getElementById('event-coordinate-status');
    const clearButton = document.getElementById('clear-event-location');
    if (!latitudeInput || !longitudeInput || !status) {
      return;
    }

    let marker = null;

    const updatePoint = (point) => {
      const lat = point.lat;
      const lon = point.lng;
      if (!marker) {
        marker = window.L.marker(point, { draggable: true }).addTo(map);
        marker.on('dragend', () => updatePoint(marker.getLatLng()));
      } else {
        marker.setLatLng(point);
      }

      latitudeInput.value = lat.toFixed(6);
      longitudeInput.value = lon.toFixed(6);
      status.textContent = `Titik lokasi dipilih · ${formatPoint(lat, lon)}`;
      if (clearButton) {
        clearButton.hidden = false;
      }
    };

    if (hasPoint) {
      updatePoint({ lat: latitude, lng: longitude });
    } else {
      status.textContent = 'Belum ada titik lokasi yang dipilih.';
    }

    map.on('click', (event) => updatePoint(event.latlng));

    if (clearButton) {
      clearButton.addEventListener('click', () => {
        if (marker) {
          map.removeLayer(marker);
          marker = null;
        }
        latitudeInput.value = '';
        longitudeInput.value = '';
        status.textContent = 'Belum ada titik lokasi yang dipilih.';
        clearButton.hidden = true;
      });
    }

    element._pungutMap = map;
  });

  const refreshMaps = () => {
    document.querySelectorAll('[data-map-role]').forEach((element) => {
      if (element._pungutMap) {
        element._pungutMap.invalidateSize();
      }
    });
  };

  window.addEventListener('resize', refreshMaps);
  document.querySelectorAll('.detail-tabs button').forEach((button) => {
    button.addEventListener('click', () => window.setTimeout(refreshMaps, 100));
  });
})();
