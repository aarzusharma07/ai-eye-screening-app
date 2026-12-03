import 'package:flutter/material.dart';
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:sqflite/sqflite.dart';
import 'package:path/path.dart' as p;
import 'services/api_service.dart';
import 'screens/login_screen.dart';
import 'screens/patient_registration_screen.dart';
// Add FFI support for Windows
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'theme/app_theme.dart';
import 'services/db_service.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();

  // sqflite FFI is only supported on desktop (Windows/Linux/macOS), not web.
  if (!kIsWeb) {
    sqfliteFfiInit();
    databaseFactory = databaseFactoryFfi;
    await DBService.init();
    final dbPath = await getDatabasesPath();
    print('🗄️ SQLite DB path: ${p.join(dbPath, 'eye_screening.db')}');
  }

  await ApiService.init();
  runApp(const EyeScreeningApp());
}

class EyeScreeningApp extends StatelessWidget {
  const EyeScreeningApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      debugShowCheckedModeBanner: false,
      title: 'Eye Screening App',
      theme: AppTheme.lightTheme,
      home: ApiService.isAuthenticated
          ? const DashboardScreen()
          : const LoginScreen(),
    );
  }
}

class DashboardScreen extends StatefulWidget {
  const DashboardScreen({super.key});

  @override
  State<DashboardScreen> createState() => _DashboardScreenState();
}

class _DashboardScreenState extends State<DashboardScreen> {
  int _screenings = 0;
  int _referrals = 0;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _loadStats();
  }

  Future<void> _loadStats() async {
    final stats = await ApiService.getDashboardStats();
    if (mounted && stats != null) {
      setState(() {
        _screenings = stats['total_visits'] ?? stats['today_visits'] ?? stats['total_patients'] ?? 0;
        _referrals = stats['total_referrals'] ?? stats['referral_counts'] ?? 0;
        _loading = false;
      });
    } else {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _showPatientsDialog() async {
    final patients = await ApiService.searchPatients();
    if (!mounted) return;
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Registered Patients'),
        content: SizedBox(
          width: 400,
          height: 300,
          child: patients.isEmpty
              ? const Center(child: Text('No patients registered yet.'))
              : ListView.separated(
                  itemCount: patients.length,
                  separatorBuilder: (_, __) => const Divider(height: 1),
                  itemBuilder: (_, idx) {
                    final p = patients[idx];
                    return ListTile(
                      leading: CircleAvatar(
                        child: Text('${p['id'] ?? ''}'),
                      ),
                      title: Text(p['name'] ?? 'Unknown'),
                      subtitle: Text(
                        'Age: ${p['age']} • ${p['gender']}${p['village'] != null ? ' • ${p['village']}' : ''}',
                      ),
                    );
                  },
                ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }

  Future<void> _showReportsDialog() async {
    final stats = await ApiService.getDashboardStats();
    if (!mounted) return;
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Screening Analytics'),
        content: stats == null
            ? const Text('Unable to load analytics from server.')
            : Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Total Patients: ${stats['total_patients'] ?? 0}'),
                  Text('Total Visits: ${stats['total_visits'] ?? 0}'),
                  Text('Today Visits: ${stats['today_visits'] ?? 0}'),
                  Text('Positive / Referred Cases: ${stats['positive_cases'] ?? 0}'),
                  Text('Negative Cases: ${stats['negative_cases'] ?? 0}'),
                  Text('Total Referrals: ${stats['referral_counts'] ?? 0}'),
                ],
              ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }

  void _showSettingsDialog() {
    final controller = TextEditingController(text: ApiService.baseUrl);
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Backend Settings'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Signed in as: ${ApiService.userName ?? 'User'} (${ApiService.userRole ?? 'Clinician'})'),
            const SizedBox(height: 12),
            TextField(
              controller: controller,
              decoration: const InputDecoration(
                labelText: 'Backend API URL',
                border: OutlineInputBorder(),
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Cancel'),
          ),
          ElevatedButton(
            onPressed: () async {
              await ApiService.updateBaseUrl(controller.text);
              if (ctx.mounted) Navigator.pop(ctx);
              _loadStats();
            },
            child: const Text('Save'),
          ),
        ],
      ),
    );
  }

  Future<void> _logout() async {
    await ApiService.logout();
    if (mounted) {
      Navigator.of(context).pushAndRemoveUntil(
        MaterialPageRoute(builder: (_) => const LoginScreen()),
        (_) => false,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            // Top Header
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(24),
              decoration: const BoxDecoration(
                gradient: LinearGradient(
                  colors: [Color(0xFF1565C0), Color(0xFF42A5F5)],
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                ),
                borderRadius: BorderRadius.only(
                  bottomLeft: Radius.circular(30),
                  bottomRight: Radius.circular(30),
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      const SizedBox(),
                      IconButton(
                        icon: const Icon(Icons.logout, color: Colors.white),
                        tooltip: 'Logout',
                        onPressed: _logout,
                      ),
                    ],
                  ),
                  const SizedBox(height: 5),
                  Text(
                    'Welcome, ${ApiService.userName ?? 'User'}!',
                    style: const TextStyle(
                      color: Colors.white70,
                      fontSize: 18,
                    ),
                  ),
                  const SizedBox(height: 5),
                  const Text(
                    'AI Eye Screening',
                    style: TextStyle(
                      color: Colors.white,
                      fontSize: 28,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                  const SizedBox(height: 8),
                  const Text(
                    'Glaucoma Detection & Risk Forecasting',
                    style: TextStyle(
                      color: Colors.white70,
                      fontSize: 14,
                    ),
                  ),
                ],
              ),
            ),

            const SizedBox(height: 25),

            // Quick Stats Card
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Container(
                padding: const EdgeInsets.all(20),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(20),
                  boxShadow: [
                    BoxShadow(
                      color: Colors.black.withOpacity(0.05),
                      blurRadius: 10,
                      offset: const Offset(0, 5),
                    ),
                  ],
                ),
                child: _loading
                    ? const Center(child: CircularProgressIndicator())
                    : Row(
                        mainAxisAlignment: MainAxisAlignment.spaceAround,
                        children: [
                          _buildStat(_screenings.toString(), 'Screenings'),
                          _buildStat(_referrals.toString(), 'Referrals'),
                          _buildStat('AI', 'Powered'),
                        ],
                      ),
              ),
            ),

            const SizedBox(height: 25),

            // Section Title
            const Padding(
              padding: EdgeInsets.symmetric(horizontal: 20),
              child: Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  'Main Features',
                  style: TextStyle(
                    fontSize: 22,
                    fontWeight: FontWeight.bold,
                    color: Color(0xFF1565C0),
                  ),
                ),
              ),
            ),

            const SizedBox(height: 15),

            // Feature Grid
            Expanded(
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                child: GridView.count(
                  crossAxisCount: 2,
                  crossAxisSpacing: 16,
                  mainAxisSpacing: 16,
                  children: [
                    GestureDetector(
                      onTap: () async {
                        await Navigator.push(
                          context,
                          MaterialPageRoute(
                            builder: (context) =>
                                PatientRegistrationScreen(),
                          ),
                        );
                        _loadStats();
                      },
                      child: _buildFeatureCard(
                        Icons.camera_alt,
                        'New Screening',
                        'Start AI analysis',
                        const Color(0xFF1565C0),
                      ),
                    ),
                    GestureDetector(
                      onTap: _showPatientsDialog,
                      child: _buildFeatureCard(
                        Icons.people,
                        'Patients',
                        'Manage records',
                        const Color(0xFF00897B),
                      ),
                    ),
                    GestureDetector(
                      onTap: _showReportsDialog,
                      child: _buildFeatureCard(
                        Icons.analytics,
                        'Reports',
                        'View analytics',
                        const Color(0xFFF57C00),
                      ),
                    ),
                    GestureDetector(
                      onTap: _showSettingsDialog,
                      child: _buildFeatureCard(
                        Icons.settings,
                        'Settings',
                        'App preferences',
                        const Color(0xFF7B1FA2),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildStat(String value, String label) {
    return Column(
      children: [
        Text(
          value,
          style: const TextStyle(
            fontSize: 26,
            fontWeight: FontWeight.bold,
            color: Color(0xFF1565C0),
          ),
        ),
        const SizedBox(height: 4),
        Text(
          label,
          style: const TextStyle(
            fontSize: 14,
            color: Colors.grey,
          ),
        ),
      ],
    );
  }

  Widget _buildFeatureCard(
      IconData icon, String title, String subtitle, Color color) {
    return Container(
      decoration: BoxDecoration(
        gradient: LinearGradient(
          colors: [color, color.withOpacity(0.8)],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        borderRadius: BorderRadius.circular(24),
        boxShadow: [
          BoxShadow(
            color: color.withOpacity(0.3),
            blurRadius: 12,
            offset: const Offset(0, 6),
          ),
        ],
      ),
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            CircleAvatar(
              radius: 24,
              backgroundColor: Colors.white.withOpacity(0.2),
              child: Icon(icon, color: Colors.white, size: 28),
            ),
            const Spacer(),
            Text(
              title,
              style: const TextStyle(
                color: Colors.white,
                fontSize: 20,
                fontWeight: FontWeight.bold,
              ),
            ),
            const SizedBox(height: 5),
            Text(
              subtitle,
              style: const TextStyle(
                color: Colors.white70,
                fontSize: 13,
              ),
            ),
          ],
        ),
      ),
    );
  }
}